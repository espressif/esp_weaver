# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test the ESP-Weaver config flow, driven the way Home Assistant drives it."""

import asyncio
from collections.abc import Generator
import copy
import json
import logging
from pathlib import Path
import string
from typing import Any, ClassVar
from unittest.mock import AsyncMock, MagicMock, patch

from aioespweaver.discovered_device import DiscoveredDevice
from aioespweaver.exceptions import DeviceConnectionError
from aioespweaver.parsers.neo_node import classic_node_config
from aioespweaver.profiles.fit import MISFIT_MODEL
from aioespweaver.profiles.product import (
    GROUP_CLASSIC,
    GROUP_NEO,
    SOURCE_BUILTIN,
    SOURCE_LOCAL,
    SOURCE_ORDER,
)
from aioespweaver.profiles.schema import (
    MODEL_GENERIC,
    parse_profile,
    parse_profile_document,
)
from aioespweaver.specs.protocols import PROTOCOL_CLASSIC, PROTOCOL_NEO
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry
import yaml

from custom_components.esp_weaver.const import (
    CONF_CUSTOM_POP,
    CONF_IDENTITY_ADVERTISED,
    CONF_NODE_ID,
    CONF_PROTOCOL,
    CONF_SECURITY_VERSION,
    DOMAIN,
)
from custom_components.esp_weaver.data import domain_data
from custom_components.esp_weaver.flows import local as local_module
from custom_components.esp_weaver.flows.const import (
    ABORT_NO_DEVICES,
    ABORT_NO_FITTING_DEVICES,
    ABORT_NO_NEW_DEVICES,
    ABORT_NODE_UNREAD,
    ABORT_SECURITY_UNKNOWN,
    ABORT_SUMMARY_FAILED,
    ERROR_CANNOT_CONNECT,
    ERROR_INVALID_DEVICE,
    ERROR_INVALID_POP,
    ERROR_POP_REQUIRED,
    ERROR_PROFILE_UNKNOWN,
    ERROR_VENDOR_UNKNOWN,
    FIELD_ACTION,
    FIELD_OVERWRITE,
    FIELD_PROFILE,
    FIELD_PROFILE_FILE,
    FIELD_SELECTED_DEVICE,
    FIELD_VENDOR,
    MESSAGE_MISMATCH_PREFIX,
    MESSAGE_PROFILE_IMPORTED,
    MESSAGE_SOURCE_PREFIX,
    NAV_ACTION_BACK,
    NAV_ACTION_NEXT,
    STEP_DEVICE_MISMATCH,
    STEP_DEVICE_SETUP,
    STEP_INIT,
    STEP_POP_INPUT,
    STEP_PROFILE_SELECT,
    STEP_PROFILE_VENDOR,
    STEP_USER,
)
from custom_components.esp_weaver.flows.flow import ESPWeaverConfigFlow
from custom_components.esp_weaver.flows.profile_choice import markdown_literal
from custom_components.esp_weaver.helpers.translations import COMMON_CATEGORY
from custom_components.esp_weaver.profiles import (
    OPTION_PROFILE,
    ProductCandidate,
    async_bind,
    loader as loader_module,
)
from custom_components.esp_weaver.profiles.loader import (
    CUSTOM_PROFILE_DIR,
    scan_builtin,
    scan_local,
)
from custom_components.esp_weaver.profiles.selection import (
    async_get_store,
    binding_of,
    update_issue_id,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from tests.conftest import (
    NODE_PRODUCT_LOCATION,
    TEST_DEVICE_NAME,
    TEST_HOST,
    TEST_NODE_ID,
    TEST_POP,
    TEST_PORT,
)
from tests.neo_fake import NEO_SWITCH, NEO_SWITCH_PARAMS

# The dropdown offers copies, not ids: the key names the shipped file itself.
SWITCH_PRODUCT = "espressif/switch"
SWITCH_KEY = f"{SOURCE_BUILTIN}:espressif/classic/switch.yaml"
LIGHTBULB_KEY = f"{SOURCE_BUILTIN}:espressif/classic/lightbulb.yaml"
LIGHT_KEY = f"{SOURCE_BUILTIN}:espressif/classic/light.yaml"
# The switch product's edition for RainMaker Neo devices: one line of the list
# with the classic edition, and the one a Neo device is bound to.
SWITCH_NEO_KEY = f"{SOURCE_BUILTIN}:espressif/neo/switch.yaml"
NODE_KEY = f"{SOURCE_BUILTIN}:{NODE_PRODUCT_LOCATION}"

# What a switch reports about itself: one device, its one parameter, and the
# model ``*``. The switch product builds one entity from it and skips nothing.
SWITCH_CONFIG: dict[str, Any] = {
    "node_id": TEST_NODE_ID,
    "info": {"model": MODEL_GENERIC},
    "devices": [
        {
            "name": "Switch",
            "type": "esp.device.switch",
            "params": [
                {
                    "name": "Power",
                    "type": "esp.param.power",
                    "data_type": "bool",
                    "properties": ["read", "write"],
                }
            ],
        }
    ],
}
SWITCH_PARAMS: dict[str, Any] = {"Switch": {"Power": True}}


def _profile(
    *,
    vendor: str = "acme",
    product: str = "bulb",
    label: str | None = "Bulb",
    model: str = "T1",
    device_type: str = "esp.device.lightbulb",
    entity_name: str = "State",
    param: str = "Power",
) -> str:
    """Return a product as a user would write it: one device, one switch entity.

    The label is left out when None, for a file shown by its id.
    """
    document: dict[str, Any] = {
        "version": 1,
        "model": model,
        "devices": [
            {
                "type": device_type,
                "entities": [
                    {
                        "platform": "switch",
                        "name": entity_name,
                        "key": "state",
                        "attributes": {
                            "state": {
                                "param": param,
                                "data_type": "bool",
                                "properties": ["read", "write"],
                            }
                        },
                    }
                ],
            }
        ],
    }
    document.update({"vendor": vendor, "product": product})
    if label is not None:
        document["product_label"] = label
    return yaml.safe_dump(document)


def _write_profile(config_dir: Path, name: str, text: str) -> None:
    """Drop a profile file where the loader reads the user's own."""
    path = config_dir / CUSTOM_PROFILE_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# A product with a file for each RainMaker SDK, as a vendor's folder holds it:
# one id, two files, told apart by the directory alone.
PLUG_PRODUCT = "acme/plug"


def _plug_key(directory: str) -> str:
    """Return the key of acme's plug as filed in a directory, "" for the vendor's."""
    return f"local:acme/{directory}/plug.yaml" if directory else "local:acme/plug.yaml"


def _write_plug(config_dir: Path, *directories: str) -> dict[str, str]:
    """Write acme's plug into each directory; return each file's hash.

    The files differ in what they call the entity, so that the hash a device
    is bound to says which file it was held against.
    """
    hashes: dict[str, str] = {}
    for directory in directories:
        text = _profile(
            product="plug",
            label="Plug",
            model=MODEL_GENERIC,
            device_type="esp.device.switch",
            entity_name=f"Power {directory or 'either'}",
        )
        key = _plug_key(directory)
        _write_profile(config_dir, key.removeprefix("local:"), text)
        hashes[directory] = parse_profile(text, key).hash
    assert len(set(hashes.values())) == len(hashes)
    return hashes


def _advertised(
    node_id: str = TEST_NODE_ID,
    ip: str = TEST_HOST,
    *,
    name: str | None = TEST_DEVICE_NAME,
    model: str | None = MODEL_GENERIC,
) -> DiscoveredDevice:
    """Return what discovery reports for a device, with the model it advertised.

    A stock device built on Espressif's reference profiles reports ``*`` as
    its model, which is what the shipped products name.
    """
    return DiscoveredDevice(
        ip=ip,
        node_id=node_id,
        port=TEST_PORT,
        device_name=name,
        model=model,
    )


def _properties(
    config: dict[str, Any], params: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Return the two properties a local control read hands back."""
    return [
        {"name": "config", "value": json.dumps(config).encode()},
        {"name": "params", "value": json.dumps(params or {}).encode()},
    ]


def _options(result: Any) -> dict[str, str]:
    """Return the form's dropdown as value → label."""
    schema = result["data_schema"].schema
    selector_field = next(iter(schema))
    return {
        option["value"]: option["label"]
        for option in schema[selector_field].config["options"]
    }


def _lines(result: Any) -> list[str]:
    """Return the vendor or product list as the user reads it, in order.

    These lists post back the line itself, which is checked here.
    """
    schema = result["data_schema"].schema
    selector_field = next(iter(schema))
    options = schema[selector_field].config["options"]
    assert all(option["value"] == option["label"] for option in options)
    return [option["label"] for option in options]


def _offers_back(result: Any) -> bool:
    """Say whether the form ends with the continue-or-back dropdown, set to continue."""
    schema = result["data_schema"].schema
    field = next((key for key in schema if str(key) == FIELD_ACTION), None)
    if field is None:
        return False
    config = schema[field].config
    return (
        config["options"] == [NAV_ACTION_NEXT, NAV_ACTION_BACK]
        and config["mode"] == "dropdown"
        and field.default() == NAV_ACTION_NEXT
    )


async def _configure(hass: HomeAssistant, result: Any, user_input: Any) -> Any:
    """Answer the form the flow is showing."""
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def _open(hass: HomeAssistant) -> Any:
    """Start the flow, which opens on the upload step."""
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def _at_vendor(hass: HomeAssistant) -> Any:
    """Start the flow and skip the upload, landing on the vendor list."""
    result = await _configure(hass, await _open(hass), {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == STEP_PROFILE_VENDOR
    return result


async def _pick(hass: HomeAssistant, result: Any, vendor: str, key: str) -> Any:
    """Walk the vendor and product steps from the vendor list."""
    result = await _configure(hass, result, {FIELD_VENDOR: vendor})
    assert result["step_id"] == STEP_PROFILE_SELECT
    return await _configure(hass, result, {FIELD_PROFILE: key})


async def _at_local(
    hass: HomeAssistant, vendor: str = "espressif", key: str = SWITCH_KEY
) -> Any:
    """Start the flow and choose a product, which sends it to the network.

    Every test about reaching a device starts here, and this is what a stock
    device's run looks like: no file of its own, and the shipped product.
    """
    return await _pick(hass, await _at_vendor(hass), vendor, key)


async def _at_device_list(
    hass: HomeAssistant, vendor: str = "espressif", key: str = SWITCH_KEY
) -> Any:
    """Run through discovery to the list of devices found."""
    result = await _at_local(hass, vendor, key)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == STEP_DEVICE_SETUP
    return result


async def _select(hass: HomeAssistant, result: Any, node_id: str = TEST_NODE_ID) -> Any:
    """Pick one device from the list."""
    return await _configure(hass, result, {FIELD_SELECTED_DEVICE: node_id})


def _device_labels(result: Any) -> list[str]:
    """Return the device list as the dropdown shows it, in order."""
    field = next(
        key for key in result["data_schema"].schema if str(key) == FIELD_SELECTED_DEVICE
    )
    options = result["data_schema"].schema[field].config["options"]
    return [option["label"] for option in options]


async def _confirm(hass: HomeAssistant, result: Any) -> Any:
    """Finish adding: the connection now creates the entry without a summary."""
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return result


def _already_added(hass: HomeAssistant, node_id: str) -> MockConfigEntry:
    """Add an entry for a node, as the flow writes one: the node id in its data."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=node_id, data={CONF_NODE_ID: node_id}
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Keep a created entry from setting the integration up.

    Home Assistant sets an entry up the moment a flow creates it. That is the
    integration's business, tested with it; here it would only reach for a
    device that is not there.
    """
    with patch(
        "custom_components.esp_weaver.async_setup_entry", return_value=True
    ) as setup:
        yield setup


@pytest.fixture
def discovered() -> Generator[AsyncMock]:
    """What mDNS turns up. Nothing, until a test says otherwise."""
    with patch(
        "custom_components.esp_weaver.flows.local.async_discover_devices",
        new_callable=AsyncMock,
        return_value=[],
    ) as discover:
        yield discover


@pytest.fixture
def security() -> Generator[MagicMock]:
    """The devices' answers about how they want to be talked to: sec0, PoP ok."""
    with patch(
        "custom_components.esp_weaver.flows.local.ESPSecurityManager"
    ) as manager_class:
        manager = manager_class.return_value
        manager.ask_device_security = AsyncMock(return_value=0)
        manager.pop_required = MagicMock(return_value=True)
        manager.test_pop_connection = AsyncMock(return_value=True)
        yield manager


@pytest.fixture
def node() -> Generator[MagicMock]:
    """The device on the other end of the local read. A switch, unless told."""
    with patch("aioespweaver.client.node_reader.ESPLocalCtrlClient") as client_class:
        client = client_class.return_value
        client.connect = AsyncMock(return_value=True)
        client.get_property_values = AsyncMock(
            return_value=_properties(SWITCH_CONFIG, SWITCH_PARAMS)
        )
        client.disconnect = AsyncMock()
        yield client


@pytest.fixture
def one_device(discovered: AsyncMock, security: MagicMock) -> None:
    """One open device on the network, which answers as a switch when read."""
    discovered.return_value = [_advertised()]


class TestOpening:
    """The first steps: the upload offer, then the product."""

    async def test_the_flow_opens_on_the_profile_step(
        self, hass: HomeAssistant
    ) -> None:
        """A profile has to be in place before the device it describes."""
        result = await _open(hass)

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_USER
        assert result["last_step"] is False
        # A profile of the user's own to import, all of it optional.
        assert set(result["data_schema"].schema) == {
            FIELD_PROFILE_FILE,
            FIELD_OVERWRITE,
        }

    async def test_skipping_it_reaches_the_product_steps(
        self, hass: HomeAssistant, discovered: AsyncMock
    ) -> None:
        """What the device is comes before how to reach it."""
        result = await _at_vendor(hass)

        result = await _pick(hass, result, "espressif", SWITCH_KEY)

        # Picking the product sends the flow to the network at once.
        discovered.assert_awaited_once()
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_DEVICES

    async def test_a_created_entry_carries_the_flow_version(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """The version is what a future migration keys on."""
        discovered.return_value = [_advertised()]
        result = await _select(hass, await _at_device_list(hass))

        result = await _confirm(hass, result)

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["version"] == 1
        assert result["minor_version"] == 1

    async def test_reaching_the_vendor_list_raises_the_update_repairs(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """A newer profile found on the way in is offered, flow finished or not.

        The list is read fresh here; the devices on the old profile are told
        about the new one even if the user closes the dialog at this step.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(entity_name="Old"))
        products, _ = scan_local(own_config_dir / CUSTOM_PROFILE_DIR, SOURCE_LOCAL)
        bound = MockConfigEntry(
            domain=DOMAIN,
            data={CONF_HOST: TEST_HOST, CONF_PORT: TEST_PORT, CONF_NODE_ID: "n1"},
            unique_id="n1",
        )
        bound.add_to_hass(hass)
        await async_bind(hass, bound, products[0])
        _write_profile(own_config_dir, "bulb.yaml", _profile(entity_name="New"))

        await _at_vendor(hass)

        issue_id = update_issue_id("acme/bulb", SOURCE_LOCAL)
        assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None


class TestMultipleBuiltinVendors:
    """Multiple vendors shipped in ``esp-weaver-profiles`` are all offered."""

    @pytest.fixture
    def multi_vendor_builtins(
        self,
        real_builtin_profiles: None,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Populate a temporary built-in package directory with two vendors."""
        (tmp_path / "espressif").mkdir()
        (tmp_path / "espressif" / "switch.yaml").write_text(
            _profile(vendor="espressif", product="switch", label=None)
        )
        (tmp_path / "acme").mkdir()
        (tmp_path / "acme" / "my_light.yaml").write_text(
            _profile(
                vendor="acme",
                product="my_light",
                label=None,
                device_type="esp.device.custom",
            )
        )
        monkeypatch.setattr(loader_module, "PROFILE_DIR", tmp_path)

    async def test_all_builtin_vendors_are_offered_without_repairs(
        self, hass: HomeAssistant, multi_vendor_builtins: None
    ) -> None:
        """Every vendor in the built-in package appears in the vendor list."""
        result = await _configure(hass, await _open(hass), {})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_PROFILE_VENDOR
        assert _lines(result) == ["acme", "espressif"]
        assert [
            issue_id
            for domain, issue_id in ir.async_get(hass).issues
            if domain == DOMAIN
        ] == []


class TestChoosingTheProduct:
    """The two steps asking which product the device is: vendor, then product.

    The list is every copy the catalog can offer, and nothing in it is
    preselected.
    """

    async def test_the_shipped_products_are_all_offered(
        self, hass: HomeAssistant
    ) -> None:
        """Every product Espressif ships is one the user can pick."""
        result = await _at_vendor(hass)

        # A list of brands, nothing else on the line: not the vendor id.
        assert _lines(result) == ["Espressif"]

        result = await _configure(hass, result, {FIELD_VENDOR: "Espressif"})

        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["description_placeholders"]["vendor"] == "Espressif"
        assert {
            "Switch-*",
            "Lightbulb-*",
            "Humidifier-*",
            "Fan-*",
            "Temperature sensor-*",
        } <= set(_lines(result))

    async def test_a_vendors_products_are_named_and_ordered_by_kind(
        self, hass: HomeAssistant
    ) -> None:
        """Each line is what is on the box: the product's name and its model."""
        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        assert "Lightbulb-*" in offered
        assert "Humidifier-*" in offered
        # The vendor was the previous step, and the device type and the group
        # are not the user's concern: none of them is on the line.
        assert "Switch-*" in offered
        assert not any(
            line.startswith("Espressif") or "esp.device" in line or "·" in line
            for line in offered
        )
        # Still ordered by kind, so like products sit together: lighting before
        # switches.
        assert offered.index("Lightbulb-*") < offered.index("Switch-*")

    async def test_product_labels_follow_home_assistant_language(
        self, hass: HomeAssistant
    ) -> None:
        """A localized label changes the list only, while the model stays literal."""
        hass.config.language = "zh-Hans"

        result = await _at_vendor(hass)
        assert _lines(result) == ["乐鑫"]
        result = await _configure(hass, result, {FIELD_VENDOR: "乐鑫"})

        offered = _lines(result)
        assert result["description_placeholders"]["vendor"] == "乐鑫"
        assert "灯泡-*" in offered
        assert "开关-*" in offered

    @pytest.mark.usefixtures("security")
    async def test_the_line_picked_is_the_product_it_names(
        self, hass: HomeAssistant, discovered: AsyncMock
    ) -> None:
        """The form posts the line itself; the product behind it is the one bound.

        The id or key is still accepted, so the choice does not depend on the
        language.
        """
        hass.config.language = "zh-Hans"
        discovered.return_value = [_advertised(model="*")]

        by_line = await _at_device_list(hass, "乐鑫", "灯泡-*")
        by_key = await _at_device_list(hass, "espressif", LIGHTBULB_KEY)

        matched = by_line["description_placeholders"]["matched"]
        assert "乐鑫 › 灯泡-" in matched
        assert by_key["description_placeholders"]["matched"] == matched

    async def test_two_vendors_with_one_name_are_told_apart_by_id(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """Each line is also what the form posts back, so no two can read the same."""
        _write_profile(
            own_config_dir,
            "clone.yaml",
            yaml.safe_dump(
                {
                    **yaml.safe_load(
                        _profile(vendor="acme", product="bulb", model="A1")
                    ),
                    "vendor_label": "Espressif",
                }
            ),
        )

        result = await _at_vendor(hass)

        assert _lines(result) == ["Espressif (acme)", "Espressif (espressif)"]
        result = await _configure(hass, result, {FIELD_VENDOR: "Espressif (acme)"})
        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["description_placeholders"]["vendor"] == "Espressif"
        assert _lines(result) == ["Bulb-A1"]

    async def test_a_vendor_not_in_the_list_is_refused(
        self, hass: HomeAssistant
    ) -> None:
        """Typing filters the vendor list; it does not invent a vendor."""
        result = await _configure(hass, await _at_vendor(hass), {FIELD_VENDOR: "acme"})

        assert result["step_id"] == STEP_PROFILE_VENDOR
        assert result["errors"] == {"base": ERROR_VENDOR_UNKNOWN}

    async def test_nothing_is_preselected(self, hass: HomeAssistant) -> None:
        """Not a shipped product, not what the firmware calls itself, no vendor."""
        result = await _at_vendor(hass)
        vendor_field = next(iter(result["data_schema"].schema))
        assert vendor_field.default is probatio.UNDEFINED

        result = await _configure(hass, result, {FIELD_VENDOR: "espressif"})

        selector_field = next(iter(result["data_schema"].schema))
        assert selector_field.default is probatio.UNDEFINED

    async def test_the_list_can_be_filtered_by_typing(
        self, hass: HomeAssistant
    ) -> None:
        """Dozens of entries need a filter; HA only renders one with custom_value.

        Text that matches no line is refused, even a prefix of a line.
        """
        result = await _at_vendor(hass)
        schema = result["data_schema"].schema
        assert schema[next(iter(schema))].config["custom_value"] is True

        result = await _configure(hass, result, {FIELD_VENDOR: "espressif"})
        schema = result["data_schema"].schema
        assert schema[next(iter(schema))].config["custom_value"] is True

        result = await _configure(hass, result, {FIELD_PROFILE: "Lightbu"})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["errors"] == {"base": ERROR_PROFILE_UNKNOWN}

    async def test_two_copies_of_one_product_are_both_offered(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """Nothing is deduplicated; each copy says where it is from, in a word."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        switch = next(p for p in products if p.id == "espressif/switch")
        assert switch.content is not None
        _write_profile(
            own_config_dir,
            "switch.yaml",
            yaml.safe_dump({**switch.content, "product_label": "My switch"}),
        )

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        # The user picks between the two; no path is needed to tell them apart.
        assert "My switch-*  [custom file]" in offered
        assert "Switch-*  [built-in]" in offered
        # A product held in one place is not marked, whatever the others do.
        assert "Lightbulb-*" in offered

    async def test_a_changed_copy_of_one_edition_is_offered_beside_the_product(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """The product's line holds two editions; a version of either is a choice."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        neo = next(
            p for p in products if p.id == SWITCH_PRODUCT and p.group == GROUP_NEO
        )
        assert neo.content is not None
        _write_profile(
            own_config_dir,
            "espressif/neo/switch.yaml",
            yaml.safe_dump({**neo.content, "product_label": "My switch"}),
        )

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        assert "My switch-*  [custom file]" in offered
        assert "Switch-*  [built-in]" in offered
        assert "Lightbulb-*" in offered

    async def test_one_source_for_the_whole_vendor_is_not_repeated(
        self, hass: HomeAssistant
    ) -> None:
        """Thirty-nine lines all saying "built-in" say nothing."""
        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        assert "Switch-*" in offered
        assert not any("[" in label for label in offered)

    async def test_an_identical_copy_is_not_a_second_line(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """The same bytes in two places are one product; there is nothing to pick."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        switch = next(p for p in products if p.id == "espressif/switch")
        assert switch.path is not None
        _write_profile(own_config_dir, "switch.yaml", switch.path.read_text())

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        # One line, unmarked: the user's folder comes first in list order, so
        # its copy stands, and the built-in one is not a second line.
        assert offered.count("Switch-*") == 1
        assert not any("[" in label for label in offered)

    async def test_the_copy_kept_from_the_first_device_hides_behind_its_original(
        self, hass: HomeAssistant
    ) -> None:
        """After one device is added, the list looks as before."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        lightbulb = next(p for p in products if p.id == "espressif/lightbulb")
        await (await async_get_store(hass)).async_put(lightbulb)

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        assert offered.count("Lightbulb-*") == 1
        assert not any("[" in label for label in offered)

    async def test_a_kept_copy_that_differs_is_a_second_line(
        self, hass: HomeAssistant
    ) -> None:
        """When the original moved on, the copy a device is bound to is a choice."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        lightbulb = next(p for p in products if p.id == "espressif/lightbulb")
        assert lightbulb.content is not None
        older = ProductCandidate.from_parsed(
            parse_profile_document(
                {**lightbulb.content, "product_label": "Lightbulb, as bound"},
                lightbulb.location,
            ),
            source=lightbulb.source,
            location=lightbulb.location,
        )
        await (await async_get_store(hass)).async_put(older)

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        offered = _lines(result)
        assert "Lightbulb-*  [built-in]" in offered
        # No hash: the word is enough to pick by, and the hash says nothing.
        assert "Lightbulb, as bound-*  [saved]" in offered
        assert "Switch-*" in offered

    async def test_the_users_own_files_are_named_by_file(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """Two files describing the same product differently are told apart by nothing else."""
        for name in ("hall", "porch"):
            _write_profile(
                own_config_dir,
                f"{name}.yaml",
                _profile(vendor="acme", product="light", label=None, entity_name=name),
            )

        result = await _configure(hass, await _at_vendor(hass), {FIELD_VENDOR: "acme"})

        # Both are custom files, so the file name is the only thing left.
        assert _lines(result) == [
            "acme/light-T1  [custom file: hall.yaml]",
            "acme/light-T1  [custom file: porch.yaml]",
        ]

    async def test_two_products_that_read_the_same_are_told_apart(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """Different products with one label and model get their file named."""
        for product in ("light_a", "light_b"):
            _write_profile(
                own_config_dir,
                f"{product}.yaml",
                _profile(vendor="acme", product=product, label="Light"),
            )

        result = await _configure(hass, await _at_vendor(hass), {FIELD_VENDOR: "acme"})

        assert _lines(result) == [
            "Light-T1  [light_a.yaml]",
            "Light-T1  [light_b.yaml]",
        ]

    async def test_a_product_not_in_the_list_is_refused(
        self, hass: HomeAssistant
    ) -> None:
        """The list can change under an open form; the form says so."""
        result = await _pick(hass, await _at_vendor(hass), "espressif", "acme/nothing")

        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["errors"] == {"base": ERROR_PROFILE_UNKNOWN}


class TestGoingBack:
    """Every form with a step before it offers the way back; a wrong pick is not final.

    Home Assistant's dialogs have no back button, so the forms end with the
    same continue-or-back choice the summary has, set to continue. The list
    itself holds only what it is a list of.
    """

    async def test_the_import_step_has_nothing_to_go_back_to(
        self, hass: HomeAssistant
    ) -> None:
        """The first form offers no back."""
        assert not _offers_back(await _open(hass))

    async def test_the_vendor_list_goes_back_to_the_import_step(
        self, hass: HomeAssistant
    ) -> None:
        """The import step is the one before the vendors; nothing need be picked."""
        result = await _at_vendor(hass)
        assert _offers_back(result)

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_USER

    async def test_the_product_list_goes_back_to_the_vendors(
        self, hass: HomeAssistant
    ) -> None:
        """Picked the wrong vendor: back to the shelf."""
        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )
        assert result["step_id"] == STEP_PROFILE_SELECT
        assert _offers_back(result)

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_PROFILE_VENDOR

    async def test_the_device_list_goes_back_to_the_products_and_scans_again(
        self, hass: HomeAssistant, one_device: None, discovered: AsyncMock
    ) -> None:
        """Picked the wrong product: the next pick looks at the network afresh."""
        result = await _at_device_list(hass)
        assert _offers_back(result)

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_PROFILE_SELECT
        result = await _configure(hass, result, {FIELD_PROFILE: SWITCH_KEY})
        assert result["step_id"] == STEP_DEVICE_SETUP
        assert discovered.await_count == 2

    async def test_the_pop_form_goes_back_to_the_device_list(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """Picked the wrong device: back to the list, with nothing tried."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = 1
        result = await _select(hass, await _at_device_list(hass))
        assert result["step_id"] == STEP_POP_INPUT
        assert _offers_back(result)

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_DEVICE_SETUP
        security.test_pop_connection.assert_not_awaited()

    @pytest.mark.parametrize(
        ("step_id", "error"),
        [
            (STEP_PROFILE_VENDOR, ERROR_VENDOR_UNKNOWN),
            (STEP_PROFILE_SELECT, ERROR_PROFILE_UNKNOWN),
            (STEP_DEVICE_SETUP, ERROR_INVALID_DEVICE),
        ],
        ids=["vendor", "product", "device"],
    )
    async def test_going_on_with_nothing_picked_is_refused(
        self, hass: HomeAssistant, one_device: None, step_id: str, error: str
    ) -> None:
        """The pick is optional only so that going back needs none."""
        result = await _at_vendor(hass)
        if step_id != STEP_PROFILE_VENDOR:
            result = await _configure(hass, result, {FIELD_VENDOR: "espressif"})
        if step_id == STEP_DEVICE_SETUP:
            result = await _configure(hass, result, {FIELD_PROFILE: SWITCH_KEY})
        assert result["step_id"] == step_id

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_NEXT})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == step_id
        assert result["errors"] == {"base": error}


class TestAfterTheProduct:
    """The product step leads straight to the network."""

    async def test_choosing_a_product_looks_for_devices(
        self, hass: HomeAssistant, discovered: AsyncMock
    ) -> None:
        """Nothing is asked between the product and the search."""
        result = await _at_local(hass)

        # Straight to the network, and out again: no form in between.
        discovered.assert_awaited_once()
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_DEVICES


class TestLocalDiscovery:
    """Finding the device on the network, and listing only the product's."""

    async def test_nothing_on_the_network_ends_the_flow(
        self, hass: HomeAssistant, discovered: AsyncMock
    ) -> None:
        """An empty network is a different problem from the wrong product."""
        result = await _at_local(hass)

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_DEVICES

    async def test_devices_already_added_are_not_offered_again(
        self, hass: HomeAssistant, discovered: AsyncMock
    ) -> None:
        """Every device found is already an entry: nothing left to add."""
        _already_added(hass, TEST_NODE_ID)
        _already_added(hass, "test_node_456")
        discovered.return_value = [
            _advertised(),
            _advertised("test_node_456", "192.168.1.101"),
        ]

        result = await _at_local(hass)

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_NEW_DEVICES

    async def test_devices_found_are_listed(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """The plain case: two devices on the network, both new, both listed."""
        discovered.return_value = [
            _advertised(),
            _advertised("test_node_456", "192.168.1.101"),
        ]

        result = await _at_device_list(hass)

        assert list(_options(result)) == [TEST_NODE_ID, "test_node_456"]
        placeholders = result["description_placeholders"]
        # The asterisk of the product's title is escaped: the line is Markdown.
        assert placeholders["matched"] == (
            "Devices matching **Espressif › Switch-\\***: 2"
        )
        # Nothing advertised nothing, so no Other device line is shown.
        assert placeholders["silent_note"] == ""

    async def test_only_the_devices_the_product_is_for_are_listed(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """Another model: not listed. No record: listed last.

        The product is picked before any device is reached, so the list is
        narrowed to what the model in its mDNS record says fits, and the user
        is not left to work out which of everything on the network their
        choice was for. The model is the only thing judged here: what the
        device is made of is settled entity by entity once it is read. A
        device whose record says nothing (older firmware) cannot be ruled out,
        so it is listed after the rest, as Other device.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [
            _advertised("a1_one", "10.0.0.1", name=None, model="A1"),
            _advertised("a2", "10.0.0.2", name=None, model="A2"),
            _advertised("old", "10.0.0.4", name=None, model=None),
            _advertised("a1_two", "10.0.0.5", name=None, model="A1"),
        ]

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {
            "a1_one": "Bulb-A1-1",
            "a1_two": "Bulb-A1-2",
            "old": "Other device-1",
        }
        placeholders = result["description_placeholders"]
        assert placeholders["matched"] == "Devices matching **acme › Bulb-A1**: 2"
        assert placeholders["silent_note"].endswith("provided): 1")
        assert "Other device" in placeholders["silent_note"]

    async def test_device_list_localizes_product_and_other_device_in_chinese(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """Under zh-Hans, both matched and silent devices use Chinese labels."""
        hass.config.language = "zh-Hans"
        profile = (
            _profile(model=MODEL_GENERIC)
            + "vendor_labels:\n  zh-Hans: 艾克米\n"
            + "product_labels:\n  zh-Hans: 灯泡\n"
        )
        _write_profile(own_config_dir, "bulb.yaml", profile)
        discovered.return_value = [
            _advertised("star", "10.0.0.1", name=None, model=MODEL_GENERIC),
            _advertised("old", "10.0.0.2", name=None, model=None),
        ]

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {
            "star": "灯泡-*-1",
            "old": "其他设备-1",
        }
        placeholders = result["description_placeholders"]
        assert "艾克米 › 灯泡-\\*" in placeholders["matched"]
        assert "其他设备" in placeholders["silent_note"]

    async def test_a_star_product_is_for_devices_reporting_the_star_model(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """``*`` is a model like any other: a vendor's A1 is not listed under it.

        A device built on the reference profile reports ``*``; one that names
        its own model belongs under its vendor's product, not Espressif's.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(model=MODEL_GENERIC))
        discovered.return_value = [
            _advertised("a1", "10.0.0.1", model="A1"),
            _advertised("star", "10.0.0.2", model=MODEL_GENERIC),
        ]

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {"star": "Bulb-*-1"}

    async def test_no_fitting_device_ends_the_flow_and_says_what_was_found(
        self, hass: HomeAssistant, own_config_dir: Path, discovered: AsyncMock
    ) -> None:
        """Devices were there; none was this product's. Not an empty list."""
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [
            _advertised("a2", "10.0.0.2", model="A2"),
            _advertised("a3", "10.0.0.3", model="A3"),
        ]

        result = await _at_local(hass, "acme", "local:bulb.yaml")

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_FITTING_DEVICES
        assert result["description_placeholders"] == {
            "product": "acme › Bulb-A1",
            "found": "2",
        }

    async def test_a_device_that_advertised_nothing_is_listed_on_its_own(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """Older firmware alone on the network is a list, not an abort.

        It is Other device, not a node id the user cannot read, and
        whether it is the product is settled once it is read.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [_advertised("old", model=None)]

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {"old": "Other device-1"}
        placeholders = result["description_placeholders"]
        assert placeholders["matched"].endswith(": 0")
        assert placeholders["silent_note"].endswith("provided): 1")
        assert "Other device" in placeholders["silent_note"]

    async def test_the_device_list_names_devices_after_the_product(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """`Bulb-T1-1`: label, model, number; neither node id nor address."""
        _write_profile(own_config_dir, "bulb.yaml", _profile())
        discovered.return_value = [
            _advertised(name=None, model="T1"),
            _advertised("other", "10.0.0.2", name="Lamp", model="T1"),
        ]
        security.ask_device_security.side_effect = [
            1,
            0,
        ]

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {
            TEST_NODE_ID: "Bulb-T1-1",
            "other": "Bulb-T1-2",
        }


class TestDeviceSetup:
    """Picking a device, and what its security level decides."""

    async def test_the_list_names_each_device_by_the_model_it_advertised(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """Label, model, number - the model the device said, which the product names."""
        discovered.return_value = [_advertised()]

        result = await _at_device_list(hass)

        assert _device_labels(result) == ["Switch-*-1"]

    async def test_a_value_not_in_the_list_never_reaches_the_flow(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """The dropdown is closed: Home Assistant refuses anything else first."""
        discovered.return_value = [_advertised()]
        result = await _at_device_list(hass)

        with pytest.raises(probatio.Invalid):
            await _select(hass, result, "invalid_node_id")

    async def test_a_device_without_security_is_read_straight_away(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """No PoP to ask for, so the entry is created once the node is read."""
        discovered.return_value = [_advertised()]
        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["title"] == "Switch"
        assert result["data"] == {
            CONF_HOST: TEST_HOST,
            CONF_PORT: TEST_PORT,
            CONF_NODE_ID: TEST_NODE_ID,
            CONF_SECURITY_VERSION: 0,
            CONF_IDENTITY_ADVERTISED: True,
        }
        assert result["result"].unique_id == TEST_NODE_ID

    @pytest.mark.parametrize("version", [1, 2])
    async def test_a_secured_device_is_asked_for_its_pop(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        version: int,
    ) -> None:
        """sec1 and sec2 both need a proof of possession before anything else."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = version

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_POP_INPUT
        # Called by its line in the list, the one name the user has seen.
        # Escaped: the text it goes into is rendered as Markdown.
        assert result["description_placeholders"] == {"device_name": "Switch-\\*-1"}

    async def test_sec1_firmware_built_without_a_pop_is_not_asked_for_one(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """The device says `no_pop`: there is no code to type, and none is stored."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = 1
        security.pop_required.return_value = False

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_SECURITY_VERSION] == 1
        assert CONF_CUSTOM_POP not in result["data"]

    async def test_sec2_is_asked_for_its_pop_whatever_the_device_says(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """SRP6a has no session without the PoP; `no_pop` there is not believed."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = 2
        security.pop_required.return_value = False

        result = await _select(hass, await _at_device_list(hass))

        assert result["step_id"] == STEP_POP_INPUT

    async def test_a_silent_secured_device_is_asked_for_its_pop_by_its_line(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """Older firmware is ``Other device-1`` here too, never its node id."""
        discovered.return_value = [
            _advertised("new", "10.0.0.1"),
            _advertised("A1B2C3D4E5F6", "10.0.0.2", model=None),
        ]
        security.ask_device_security.return_value = 1

        result = await _select(
            hass, await _at_device_list(hass), node_id="A1B2C3D4E5F6"
        )

        assert result["step_id"] == STEP_POP_INPUT
        assert result["description_placeholders"] == {"device_name": "Other device-1"}

    @pytest.mark.parametrize(
        "failure",
        [TimeoutError("timeout"), DeviceConnectionError("network")],
        ids=["timeout", "network"],
    )
    async def test_a_device_that_did_not_answer_in_the_scan_is_asked_again(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
        failure: Exception,
    ) -> None:
        """Listed anyway, and asked once more when picked.

        Its HTTP server was still starting when the list was built; by the
        time a person has read the list and picked it, it answers - here as
        sec0, so no PoP is asked for and the entry records what it said.
        """
        discovered.return_value = [_advertised()]
        security.ask_device_security.side_effect = [
            failure,
            0,
        ]

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_SECURITY_VERSION] == 0
        assert security.ask_device_security.await_count == 2

    async def test_a_device_that_never_answers_is_not_added(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """Undetected twice over, the flow ends rather than guessing either way."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.side_effect = [
            TimeoutError("scan"),
            TimeoutError("retry"),
        ]

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_SECURITY_UNKNOWN
        # Called by its line in the list, the one name the user has seen.
        # Escaped: the text it goes into is rendered as Markdown.
        assert result["description_placeholders"] == {"device_name": "Switch-\\*-1"}
        security.test_pop_connection.assert_not_awaited()

    async def test_a_device_reached_but_not_read_is_no_answer_either(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """The manager's sec1 fallback is not taken for the device's word.

        Told the device requires a code, the user would type one the device
        may never check. The flow only acts on what the device itself said.
        """
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = None

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_SECURITY_UNKNOWN

    async def test_a_detection_that_hangs_is_cut_short(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The overall timeout is a backstop for a hang neither side reports.

        The detector never answers and its own timeout is far off; the flow's
        total budget cuts the wait, the device is listed with its security
        unknown, and the question is put to it again once it is picked.
        """
        monkeypatch.setattr(local_module, "SECURITY_DETECT_TIMEOUT", 60)
        monkeypatch.setattr(local_module, "SECURITY_DETECT_TOTAL_TIMEOUT", 0.01)
        calls = 0

        async def hang_once(*_: Any) -> int:
            nonlocal calls
            calls += 1
            if calls == 1:
                await asyncio.sleep(3600)
            return 2

        security.ask_device_security.side_effect = hang_once
        discovered.return_value = [_advertised()]

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_POP_INPUT
        assert calls == 2

    async def test_a_detection_that_is_cancelled_cancels_the_flow(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
    ) -> None:
        """Cancellation is passed on, not written down as an answer."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.side_effect = asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await _at_device_list(hass)


class TestPopInput:
    """The proof of possession a sec1 or sec2 device needs."""

    @pytest.fixture
    async def pop_form(
        self, hass: HomeAssistant, discovered: AsyncMock, security: MagicMock
    ) -> Any:
        """Reach the PoP form for one sec1 device."""
        discovered.return_value = [_advertised()]
        security.ask_device_security.return_value = 1
        result = await _select(hass, await _at_device_list(hass))
        assert result["step_id"] == STEP_POP_INPUT
        return result

    async def test_an_empty_pop_is_asked_for_again(
        self, hass: HomeAssistant, pop_form: Any
    ) -> None:
        """Nothing was typed, so nothing is tried."""
        result = await _configure(hass, pop_form, {CONF_CUSTOM_POP: ""})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_POP_INPUT
        assert result["errors"] == {"base": ERROR_POP_REQUIRED}

    async def test_a_pop_the_device_rejects_is_said_so(
        self, hass: HomeAssistant, pop_form: Any, security: MagicMock
    ) -> None:
        """The device said no: a wrong code, to be corrected on the form."""
        security.test_pop_connection.return_value = False

        result = await _configure(hass, pop_form, {CONF_CUSTOM_POP: "wrong_pop"})

        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": ERROR_INVALID_POP}

    async def test_a_device_that_cannot_be_reached_is_not_blamed_on_the_pop(
        self,
        hass: HomeAssistant,
        pop_form: Any,
        security: MagicMock,
    ) -> None:
        """A dropped connection says nothing about the code that was typed.

        Which failures of a handshake count as one is the library's to say.
        """
        security.test_pop_connection.side_effect = DeviceConnectionError(
            "Connection Failure"
        )

        result = await _configure(hass, pop_form, {CONF_CUSTOM_POP: TEST_POP})

        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": ERROR_CANNOT_CONNECT}

    async def test_a_pop_the_device_accepts_goes_into_the_entry(
        self, hass: HomeAssistant, pop_form: Any, security: MagicMock, node: MagicMock
    ) -> None:
        """The code is what every later connection will need."""
        result = await _configure(hass, pop_form, {CONF_CUSTOM_POP: TEST_POP})

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_CUSTOM_POP] == TEST_POP
        assert result["data"][CONF_SECURITY_VERSION] == 1
        security.test_pop_connection.assert_awaited_once_with(
            TEST_HOST, TEST_POP, TEST_PORT, PROTOCOL_CLASSIC
        )


class TestNeoDevice:
    """A RainMaker Neo node is set up through the same steps as a classic one."""

    @pytest.fixture
    def neo_node(self) -> Generator[MagicMock]:
        """The Neo switch on the other end of the local read."""
        with patch("aioespweaver.client.node_reader.RMakerNeoClient") as client_class:
            client = client_class.return_value
            client.connect = AsyncMock(return_value=True)
            # As the Neo client hands them over: parsed, in the classic shape.
            client.get_property_values = AsyncMock(
                return_value=[
                    {"name": "config", "value": classic_node_config(NEO_SWITCH)},
                    {"name": "params", "value": NEO_SWITCH_PARAMS},
                ]
            )
            client.disconnect = AsyncMock()
            yield client_class

    @pytest.fixture
    def neo_device(self, discovered: AsyncMock, security: MagicMock) -> None:
        """One Neo node on the network: no model in its record, a PoP to give."""
        discovered.return_value = [
            DiscoveredDevice(
                ip=TEST_HOST,
                node_id=TEST_NODE_ID,
                port=TEST_PORT,
                protocol=PROTOCOL_NEO,
            )
        ]
        security.ask_device_security.return_value = 1

    async def test_it_is_listed_and_asked_about_on_its_own_endpoints(
        self, hass: HomeAssistant, neo_device: None, security: MagicMock
    ) -> None:
        """Neo advertises no model, so it is listed as older firmware is."""
        result = await _at_device_list(hass)

        assert _options(result) == {TEST_NODE_ID: "Other device-1"}
        security.ask_device_security.assert_awaited_with(
            TEST_HOST, TEST_PORT, PROTOCOL_NEO
        )

    async def test_the_entry_remembers_the_protocol(
        self,
        hass: HomeAssistant,
        neo_device: None,
        security: MagicMock,
        neo_node: MagicMock,
        node: MagicMock,
    ) -> None:
        """Every later connection is told which endpoints the node answers on."""
        result = await _select(hass, await _at_device_list(hass))
        assert result["step_id"] == STEP_POP_INPUT

        result = await _configure(hass, result, {CONF_CUSTOM_POP: TEST_POP})

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"]["protocol"] == "neo"
        assert result["data"][CONF_CUSTOM_POP] == TEST_POP
        assert result["data"][CONF_SECURITY_VERSION] == 1
        assert result["data"][CONF_NODE_ID] == TEST_NODE_ID
        # Unjudged by model, as any device whose record names none.
        assert result["data"][CONF_IDENTITY_ADVERTISED] is False
        security.test_pop_connection.assert_awaited_once_with(
            TEST_HOST, TEST_POP, TEST_PORT, PROTOCOL_NEO
        )
        # Read with the Neo client, and with no other.
        neo_node.assert_called_once()
        assert neo_node.call_args.kwargs["pop"] == TEST_POP
        node.connect.assert_not_awaited()
        assert result["options"][OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    @pytest.fixture
    def neo_plug(
        self, own_config_dir: Path, discovered: AsyncMock, security: MagicMock
    ) -> None:
        """Acme's Neo plug, model N1, and an open Neo node that advertises that model."""
        _write_profile(
            own_config_dir,
            _plug_key(GROUP_NEO).removeprefix("local:"),
            _profile(
                product="plug",
                label="Plug",
                model="N1",
                device_type="esp.device.switch",
            ),
        )
        discovered.return_value = [
            DiscoveredDevice(
                ip=TEST_HOST,
                node_id=TEST_NODE_ID,
                port=TEST_PORT,
                protocol=PROTOCOL_NEO,
                model="N1",
            )
        ]

    async def test_a_model_it_advertises_lists_it_under_its_product(
        self, hass: HomeAssistant, neo_plug: None
    ) -> None:
        """The record is read the same under either service."""
        result = await _at_device_list(hass, "acme", _plug_key(GROUP_NEO))

        assert _options(result) == {TEST_NODE_ID: "Plug-N1-1"}

    async def test_a_model_it_advertises_is_one_it_is_held_to(
        self, hass: HomeAssistant, neo_plug: None, neo_node: MagicMock
    ) -> None:
        """As a classic device is: the node read reports another model, and is stopped."""
        assert NEO_SWITCH["config"]["info"]["model"] != "N1"

        result = await _select(
            hass, await _at_device_list(hass, "acme", _plug_key(GROUP_NEO))
        )

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_DEVICE_MISMATCH

    async def test_a_model_it_advertises_and_reports_binds_it(
        self, hass: HomeAssistant, neo_plug: None, neo_node: MagicMock
    ) -> None:
        """The entry records that the model was advertised, so a rebind judges it too."""
        config = copy.deepcopy(NEO_SWITCH)
        config["config"]["info"]["model"] = "N1"
        neo_node.return_value.get_property_values.return_value = [
            {"name": "config", "value": classic_node_config(config)},
            {"name": "params", "value": NEO_SWITCH_PARAMS},
        ]

        result = await _select(
            hass, await _at_device_list(hass, "acme", _plug_key(GROUP_NEO))
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"]["protocol"] == "neo"
        assert result["data"][CONF_IDENTITY_ADVERTISED] is True
        assert result["options"][OPTION_PROFILE]["id"] == PLUG_PRODUCT

    @pytest.fixture
    def both_kinds(self, discovered: AsyncMock, security: MagicMock) -> None:
        """A classic switch and a Neo switch on the network, both open."""
        discovered.return_value = [
            _advertised("classic1", "10.0.0.1", name=None),
            DiscoveredDevice(
                ip="10.0.0.2", node_id="neo1", port=TEST_PORT, protocol=PROTOCOL_NEO
            ),
        ]

    def test_an_sdk_known_before_any_product_is_picked_settles_nothing(self) -> None:
        """With no product picked there is no file to choose between."""
        flow = ESPWeaverConfigFlow()
        flow._sdk = PROTOCOL_NEO.key

        flow._settle_edition()

        assert flow._chosen is None

    async def test_the_product_is_listed_once_for_both_sdks(
        self, hass: HomeAssistant
    ) -> None:
        """One Switch to pick: its two editions are not the user's to choose between."""
        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        lines = _lines(result)
        assert lines.count("Switch-*") == 1
        assert not [line for line in lines if "Neo" in line]
        # The 35 device types and the test node's product, not twice that.
        assert len(lines) == 36

    @pytest.mark.parametrize("key", [SWITCH_KEY, SWITCH_NEO_KEY])
    async def test_devices_of_both_sdks_are_listed_and_not_told_apart(
        self, hass: HomeAssistant, both_kinds: None, key: str
    ) -> None:
        """Both are looked for; which SDK a device is built on is the flow's to know.

        No line says "Neo". Either edition's key names the same line of the
        product list.
        """
        result = await _at_device_list(hass, key=key)

        assert _options(result) == {
            "classic1": "Switch-*-1",
            "neo1": "Other device-1",
        }

    @pytest.mark.parametrize(
        ("picked", "directory", "protocol"),
        [("classic1", GROUP_CLASSIC, None), ("neo1", GROUP_NEO, "neo")],
        ids=["classic", "neo"],
    )
    async def test_the_device_picked_decides_the_file_it_is_bound_to(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        both_kinds: None,
        neo_node: MagicMock,
        node: MagicMock,
        picked: str,
        directory: str,
        protocol: str | None,
    ) -> None:
        """The SDK noted for the device at discovery picks the file it is held against.

        One product, one id; the file under ``classic/`` for the RainMaker
        device and the one under ``neo/`` for the RainMaker Neo device.
        """
        hashes = _write_plug(own_config_dir, GROUP_CLASSIC, GROUP_NEO)
        result = await _at_device_list(hass, "acme", _plug_key(GROUP_CLASSIC))
        assert _options(result) == {"classic1": "Plug-*-1", "neo1": "Other device-1"}

        result = await _select(hass, result, picked)

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["options"][OPTION_PROFILE]["id"] == PLUG_PRODUCT
        assert result["options"][OPTION_PROFILE]["hash"] == hashes[directory]
        assert result["data"].get("protocol") == protocol

    @pytest.mark.parametrize(
        ("directories", "picked", "bound"),
        [
            # One file for both, as a vendor not sorting by SDK keeps it.
            (("",), "classic1", ""),
            (("",), "neo1", ""),
            # A directory for one SDK only: the other falls back on the
            # vendor's own.
            (("", GROUP_NEO), "classic1", ""),
            (("", GROUP_NEO), "neo1", GROUP_NEO),
            (("", GROUP_CLASSIC), "classic1", GROUP_CLASSIC),
            (("", GROUP_CLASSIC), "neo1", ""),
            # Both directories and a file beside them: the directory wins.
            (("", GROUP_CLASSIC, GROUP_NEO), "classic1", GROUP_CLASSIC),
            (("", GROUP_CLASSIC, GROUP_NEO), "neo1", GROUP_NEO),
        ],
    )
    async def test_the_sdks_directory_is_looked_in_first_then_the_vendors(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        both_kinds: None,
        neo_node: MagicMock,
        node: MagicMock,
        directories: tuple[str, ...],
        picked: str,
        bound: str,
    ) -> None:
        """A vendor may sort its files by SDK, keep them together, or both."""
        hashes = _write_plug(own_config_dir, *directories)
        result = await _pick(hass, await _at_vendor(hass), "acme", "Plug-*")
        assert list(_options(result)) == ["classic1", "neo1"]

        result = await _select(hass, result, picked)

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["options"][OPTION_PROFILE]["hash"] == hashes[bound]

    async def test_another_device_picked_after_going_back_gets_its_own_file(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        both_kinds: None,
        security: MagicMock,
        neo_node: MagicMock,
        node: MagicMock,
    ) -> None:
        """The file follows the device picked last, not the one picked first."""

        async def _asked(host: str, port: int, protocol: Any) -> int:
            return 1 if protocol is PROTOCOL_NEO else 0

        security.ask_device_security.side_effect = _asked
        hashes = _write_plug(own_config_dir, GROUP_CLASSIC, GROUP_NEO)
        result = await _at_device_list(hass, "acme", _plug_key(GROUP_NEO))
        result = await _select(hass, result, "neo1")
        assert result["step_id"] == STEP_POP_INPUT

        result = await _configure(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})
        assert result["step_id"] == STEP_DEVICE_SETUP
        result = await _select(hass, result, "classic1")

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["options"][OPTION_PROFILE]["hash"] == hashes[GROUP_CLASSIC]
        assert "protocol" not in result["data"]

    @pytest.mark.parametrize(
        ("file", "listed"),
        [("acme/classic/bulb.yaml", "classic1"), ("acme/neo/bulb.yaml", "neo1")],
        ids=["classic-only", "neo-only"],
    )
    async def test_a_product_written_for_one_sdk_lists_its_devices_alone(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        both_kinds: None,
        file: str,
        listed: str,
    ) -> None:
        """A product with no edition for a device's SDK has nothing to hold it against."""
        _write_profile(own_config_dir, file, _profile(model=MODEL_GENERIC))

        result = await _at_device_list(hass, "acme", f"local:{file}")

        assert list(_options(result)) == [listed]

    async def test_a_product_with_no_edition_for_any_device_found_ends_the_flow(
        self, hass: HomeAssistant, own_config_dir: Path, neo_device: None
    ) -> None:
        """Devices were there; the product is written for the other SDK."""
        _write_profile(
            own_config_dir, "acme/classic/bulb.yaml", _profile(model=MODEL_GENERIC)
        )

        result = await _at_local(hass, "acme", "local:acme/classic/bulb.yaml")

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NO_FITTING_DEVICES
        assert result["description_placeholders"]["found"] == "1"

    async def test_a_product_filed_under_neither_set_lists_both(
        self, hass: HomeAssistant, own_config_dir: Path, both_kinds: None
    ) -> None:
        """A profile of the user's own says nothing of the SDK, and is for either."""
        _write_profile(own_config_dir, "bulb.yaml", _profile(model=MODEL_GENERIC))

        result = await _at_device_list(hass, "acme", "local:bulb.yaml")

        assert _options(result) == {
            "classic1": "Bulb-*-1",
            "neo1": "Other device-1",
        }

    async def test_a_classic_entry_is_written_as_it_always_was(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """No key is added to the entries of devices that are not Neo."""
        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "protocol" not in result["data"]


class TestReadingTheNode:
    """What the device says it is made of is what the summary is built from."""

    async def test_a_device_that_will_not_answer_is_not_added(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """Nothing to check a product against means nothing to add.

        Binding it to anything unconfirmed would show a device that looks set
        up and is not. The flow ends with the reason; the user adds it again
        once it answers.
        """
        node.connect.return_value = False

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NODE_UNREAD
        assert not hass.config_entries.async_entries(DOMAIN)
        node.disconnect.assert_awaited_once()

    async def test_a_device_that_drops_mid_read_is_not_added(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """Answering the handshake is no promise of answering the read.

        The client answers None for a read that went unanswered, and the flow
        treats that as a node that never said what it is made of.
        """
        node.get_property_values.return_value = None

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NODE_UNREAD
        node.disconnect.assert_awaited_once()

    async def test_a_device_that_answers_is_rehearsed_against_the_product(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """The object model the device sends is what the report is built from.

        The service is one the switch product does not declare: a service is
        not a device type, so it does not make the node another product's,
        and shows up as skipped rather than as a mismatch.
        """
        node.get_property_values.return_value = _properties(
            {
                **SWITCH_CONFIG,
                "services": [
                    {"name": "Diffuser", "type": "esp.service.aroma", "params": []}
                ],
            },
            SWITCH_PARAMS,
        )

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        node.disconnect.assert_awaited_once()


class TestSetupSummary:
    """The product is bound as soon as the node is read.

    What it would build, and which entities it cannot, is written to the log:
    the form that used to spell it out is gone. A skipped entity is logged at
    INFO, an undeclared type at WARNING, and a parameter conflict at ERROR.
    """

    @staticmethod
    def _reports(node: MagicMock, config: dict[str, Any]) -> None:
        """Have the device answer the read with this object model."""
        node.get_property_values.return_value = _properties(config)

    async def test_a_device_the_product_covered_is_added(
        self,
        hass: HomeAssistant,
        one_device: None,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The happy path creates the entry; the log names the entities."""
        caplog.set_level(logging.DEBUG, logger="custom_components.esp_weaver")
        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "creates 1 entities" in caplog.text

    async def test_a_parameter_the_device_never_reported_is_logged(
        self,
        hass: HomeAssistant,
        one_device: None,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Naming the parameter is the whole point: matching is exact."""
        caplog.set_level(logging.INFO, logger="custom_components.esp_weaver")
        self._reports(
            node,
            {
                "info": {"model": MODEL_GENERIC},
                "devices": [
                    {"name": "Switch", "type": "esp.device.switch", "params": []},
                ],
            },
        )

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "does not report" in caplog.text
        assert "`Power`" in caplog.text or "Power" in caplog.text
        assert "left out 1 entities" in caplog.text

    async def test_a_parameter_the_device_describes_otherwise_is_logged(
        self,
        hass: HomeAssistant,
        one_device: None,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A field the profile states and the device contradicts is spelled out."""
        caplog.set_level(logging.ERROR, logger="custom_components.esp_weaver")
        self._reports(
            node,
            {
                "info": {"model": MODEL_GENERIC},
                "devices": [
                    {
                        "name": "Switch",
                        "type": "esp.device.switch",
                        "params": [
                            {
                                "name": "Power",
                                "type": "esp.param.power",
                                "data_type": "bool",
                                "properties": ["read"],
                            }
                        ],
                    },
                ],
            },
        )

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "disagree about its parameters" in caplog.text

    async def test_a_type_the_product_did_not_claim_is_logged(
        self,
        hass: HomeAssistant,
        one_device: None,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """That device produces no entities at all, which is worth knowing."""
        caplog.set_level(logging.INFO, logger="custom_components.esp_weaver")
        self._reports(
            node,
            {
                **SWITCH_CONFIG,
                "services": [
                    {"name": "Diffuser", "type": "esp.service.aroma", "params": []}
                ],
            },
        )

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "esp.service.aroma" in caplog.text
        assert "types with no profile" in caplog.text

    async def test_a_node_with_both_troubles_is_still_added(
        self,
        hass: HomeAssistant,
        one_device: None,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Neither half may hide the other; the device is bound either way."""
        caplog.set_level(logging.INFO, logger="custom_components.esp_weaver")
        self._reports(
            node,
            {
                "info": {"model": MODEL_GENERIC},
                "devices": [
                    {"name": "Switch", "type": "esp.device.switch", "params": []},
                ],
                "services": [
                    {"name": "Diffuser", "type": "esp.service.aroma", "params": []}
                ],
            },
        )

        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "left out" in caplog.text
        assert "esp.service.aroma" in caplog.text

    async def test_confirming_creates_the_entry_bound_to_the_product(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """What it creates is bound to the product that was rehearsed."""
        result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        binding = binding_of(result["result"])
        assert binding is not None
        assert binding.id == SWITCH_PRODUCT
        store = await async_get_store(hass)
        assert store.get(binding.id, binding.hash) is not None

    async def test_a_type_the_product_does_not_declare_is_unknown_not_a_mismatch(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A node of two types, under a product declaring one: added, not refused.

        Device types are not part of the identity; the model is. The type the
        product does not declare is logged as unknown.
        """
        caplog.set_level(logging.INFO, logger="custom_components.esp_weaver")
        discovered.return_value = [_advertised()]
        self._reports(
            node,
            {
                "devices": [
                    {
                        "name": "Light",
                        "type": "esp.device.lightbulb",
                        "params": [{"name": "Power"}],
                    },
                    {
                        "name": "Sensor",
                        "type": "esp.device.temperature-sensor",
                        "params": [{"name": "Temperature"}],
                    },
                ],
                "info": {"model": MODEL_GENERIC},
            },
        )
        result = await _select(hass, await _at_device_list(hass, key=LIGHTBULB_KEY))

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "esp.device.temperature-sensor" in caplog.text

    async def test_a_device_that_advertised_nothing_is_not_judged_on_its_model(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """The model is not held against older firmware, which reports its project name.

        The entry remembers the leniency for a rebind.
        """
        discovered.return_value = [_advertised("old", model=None)]
        self._reports(node, {**SWITCH_CONFIG, "info": {"model": "led_light"}})

        result = await _select(hass, await _at_device_list(hass), "old")

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_IDENTITY_ADVERTISED] is False

    async def test_a_device_that_advertised_nothing_is_added_not_refused(
        self,
        hass: HomeAssistant,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Nothing to judge it by: it is added; the log says what the product missed.

        A lightbulb under the switch product gets no entity; the type is logged.
        """
        caplog.set_level(logging.INFO, logger="custom_components.esp_weaver")
        discovered.return_value = [_advertised("old", model=None)]
        self._reports(
            node,
            {
                "devices": [{"name": "Light", "type": "esp.device.lightbulb"}],
                "info": {"model": "led_light"},
            },
        )
        result = await _at_device_list(hass, "espressif", SWITCH_KEY)

        result = await _select(hass, result, "old")

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert "esp.device.lightbulb" in caplog.text

    async def test_a_mismatch_read_again_is_shown_again(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """The same fetch on the mismatch form: nothing is chosen for the user."""
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [_advertised(model="A1")]
        result = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )
        assert result["step_id"] == STEP_DEVICE_MISMATCH

        again = await hass.config_entries.flow.async_configure(result["flow_id"])

        assert again["type"] is FlowResultType.FORM
        assert again["step_id"] == STEP_DEVICE_MISMATCH
        assert again["description_placeholders"] == result["description_placeholders"]

    async def test_a_device_held_by_another_dialog_is_not_added_twice(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """A second dialog that picks the device ends, and says why.

        The first is waiting on its mismatch form, with the device's id taken.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [_advertised(model="A1")]
        first = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )
        assert first["step_id"] == STEP_DEVICE_MISMATCH

        second = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )

        assert second["type"] is FlowResultType.ABORT
        assert second["reason"] == "already_in_progress"
        strings = json.loads(
            Path("custom_components/esp_weaver/strings.json").read_text()
        )
        assert "already_in_progress" in strings["config"]["abort"]

    async def test_a_mismatch_can_be_replaced_without_reconnecting(
        self,
        hass: HomeAssistant,
        own_config_dir: Path,
        discovered: AsyncMock,
        security: MagicMock,
        node: MagicMock,
    ) -> None:
        """A fitting second product uses the device that is already connected."""
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        discovered.return_value = [_advertised(model="A1")]
        result = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )
        assert result["step_id"] == STEP_DEVICE_MISMATCH

        result = await _configure(hass, result, {})
        assert result["step_id"] == STEP_PROFILE_VENDOR
        result = await _pick(hass, result, "espressif", SWITCH_KEY)

        assert result["type"] is FlowResultType.CREATE_ENTRY
        discovered.assert_awaited_once()

    async def test_a_rehearsal_that_raises_ends_the_flow_without_an_entry(
        self, hass: HomeAssistant, one_device: None, node: MagicMock
    ) -> None:
        """A choice nobody has seen the result of is not bound.

        The bug is logged with a traceback; the flow ends saying the summary
        failed rather than quietly creating an entry behind it.
        """
        with patch(
            "custom_components.esp_weaver.flows.profile_choice.build_preview",
            side_effect=ValueError("malformed profile"),
        ):
            result = await _select(hass, await _at_device_list(hass))

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_SUMMARY_FAILED
        assert not hass.config_entries.async_entries(DOMAIN)


class TestServerRenderedMessages:
    """The fragments the flow renders itself: English must have every key."""

    EXPECTED: ClassVar[dict[str, set[str]]] = {
        MESSAGE_PROFILE_IMPORTED: {"filename"},
        **{f"{MESSAGE_SOURCE_PREFIX}{source}": set() for source in SOURCE_ORDER},
        **{f"{MESSAGE_MISMATCH_PREFIX}{reason}": set() for reason in (MISFIT_MODEL,)},
    }

    @pytest.mark.parametrize(
        "catalogue",
        ["strings.json", "translations/en.json", "translations/zh-Hans.json"],
    )
    def test_every_message_is_in_every_language(self, catalogue: str) -> None:
        """Each key the code asks for, with exactly the fields it fills in."""
        root = Path(__file__).parents[2] / "custom_components" / DOMAIN
        text = (root / catalogue).read_text(encoding="utf-8")
        common = json.loads(text)[COMMON_CATEGORY]

        for key, placeholders in self.EXPECTED.items():
            assert key in common, f"{catalogue} has no common.{key}"
            named = {
                field
                for _, field, _, _ in string.Formatter().parse(common[key])
                if field
            }
            assert named == placeholders, f"{catalogue} common.{key}"

    async def test_the_message_follows_the_servers_language(
        self, hass: HomeAssistant, own_config_dir: Path
    ) -> None:
        """The label is built here, so it is the server's language it follows."""
        await hass.config.async_update(language="zh-Hans")
        root = Path(__file__).parents[2] / "custom_components" / DOMAIN
        text = (root / "translations" / "zh-Hans.json").read_text(encoding="utf-8")
        custom = json.loads(text)[COMMON_CATEGORY][f"{MESSAGE_SOURCE_PREFIX}local"]
        assert custom != "custom file"
        products, _ = scan_builtin(SOURCE_BUILTIN)
        switch = next(p for p in products if p.id == "espressif/switch")
        assert switch.content is not None
        _write_profile(
            own_config_dir,
            "switch.yaml",
            yaml.safe_dump({**switch.content, "product_label": "My switch"}),
        )

        result = await _configure(
            hass, await _at_vendor(hass), {FIELD_VENDOR: "espressif"}
        )

        assert [line for line in _lines(result) if line.endswith(f"[{custom}]")]


class TestDeviceNaming:
    """A device is named what its node calls it.

    The name is the one thing about a device that shows everywhere, so it is
    the one the firmware reports - the `Name` parameter, which the user may
    have set, or the name the device is declared under. What was advertised
    over mDNS before the node was read is the fallback, and the id the last.
    """

    BULB_CONFIG: dict[str, Any] = {
        "devices": [
            {
                "name": "Light",
                "type": "esp.device.lightbulb",
                "params": [{"name": "Power"}],
            }
        ],
        "info": {"model": "T1"},
    }

    @pytest.fixture
    def acme(self, own_config_dir: Path, security: MagicMock, node: MagicMock) -> None:
        """Acme's bulb, and a bulb on the network that is one."""
        _write_profile(own_config_dir, "bulb.yaml", _profile(vendor="acme"))
        node.get_property_values.return_value = _properties(self.BULB_CONFIG)

    @staticmethod
    async def _added(
        hass: HomeAssistant, discovered: AsyncMock, name: str | None
    ) -> Any:
        """Add the one bulb on the network as Acme's, and return the result."""
        discovered.return_value = [_advertised(name=name, model="T1")]
        result = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )
        return await _confirm(hass, result)

    async def test_a_device_is_called_what_its_one_device_is(
        self, hass: HomeAssistant, acme: None, discovered: AsyncMock
    ) -> None:
        """`Light`, not `acme-<node id>`: what the firmware calls it."""
        result = await self._added(hass, discovered, None)

        assert result["title"] == "Light"

    async def test_the_name_parameter_is_what_the_device_is_called(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """The user renamed it in the app; the node config still says `Light`."""
        config = {
            "devices": [
                {
                    "name": "Light",
                    "type": "esp.device.lightbulb",
                    "params": [
                        {"name": "Name", "type": "esp.param.name"},
                        {"name": "Power"},
                    ],
                }
            ],
            "info": {"model": "T1"},
        }
        node.get_property_values.return_value = _properties(
            config, {"Light": {"Name": "Bedroom light", "Power": True}}
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "Bedroom light"

    async def test_an_empty_name_parameter_leaves_the_declared_name(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """A `Name` of blanks names nothing; the declared name stands."""
        config = {
            "devices": [
                {
                    "name": "Light",
                    "type": "esp.device.lightbulb",
                    "params": [{"name": "Name", "type": "esp.param.name"}],
                }
            ],
            "info": {"model": "T1"},
        }
        node.get_property_values.return_value = _properties(
            config, {"Light": {"Name": "  "}}
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "Light"

    async def test_a_node_of_several_devices_goes_by_its_own_name(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """Two lights, two names; the node's own name covers both."""
        node.get_property_values.return_value = _properties(
            {
                "devices": [
                    {"name": "Light", "type": "esp.device.lightbulb", "params": []},
                    {"name": "Lamp", "type": "esp.device.lightbulb", "params": []},
                ],
                "info": {"name": "Bedroom", "model": "T1"},
            }
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "Bedroom"

    async def test_a_node_of_several_devices_with_no_name_takes_the_first(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """No node name to fall back on: the first device's, not the node id."""
        node.get_property_values.return_value = _properties(
            {
                "devices": [
                    {"name": "Light", "type": "esp.device.lightbulb", "params": []},
                    {"name": "Lamp", "type": "esp.device.lightbulb", "params": []},
                ],
                "info": {"model": "T1"},
            }
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "Light"

    async def test_a_node_config_that_names_nothing_is_an_other_device(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """Nothing to call it by: not a vendor's name, not the node id."""
        node.get_property_values.return_value = _properties(
            {
                "devices": [{"type": "esp.device.lightbulb", "params": []}],
                "info": {"model": "T1"},
            }
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "Other device"

    async def test_a_node_config_that_names_nothing_is_localized_in_chinese(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """The fallback entry title follows Home Assistant's language."""
        hass.config.language = "zh-Hans"
        node.get_property_values.return_value = _properties(
            {
                "devices": [{"type": "esp.device.lightbulb", "params": []}],
                "info": {"model": "T1"},
            }
        )

        result = await self._added(hass, discovered, None)

        assert result["title"] == "其他设备"

    async def test_the_node_outranks_the_name_advertised_over_mdns(
        self, hass: HomeAssistant, acme: None, discovered: AsyncMock
    ) -> None:
        """Both paths name the device the same way: by what the node says."""
        result = await self._added(hass, discovered, TEST_DEVICE_NAME)

        assert result["title"] == "Light"

    async def test_the_advertised_name_serves_when_the_node_names_nothing(
        self, hass: HomeAssistant, acme: None, node: MagicMock, discovered: AsyncMock
    ) -> None:
        """Better than the id: a name the firmware did give, if only over mDNS."""
        node.get_property_values.return_value = _properties(
            {
                "devices": [{"type": "esp.device.lightbulb", "params": []}],
                "info": {"model": "T1"},
            }
        )

        result = await self._added(hass, discovered, TEST_DEVICE_NAME)

        assert result["title"] == TEST_DEVICE_NAME

    async def test_the_name_does_not_follow_the_product(
        self,
        hass: HomeAssistant,
        acme: None,
        own_config_dir: Path,
        discovered: AsyncMock,
    ) -> None:
        """The product is zeta's; the device is still a Light."""
        _write_profile(own_config_dir, "zeta.yaml", _profile(vendor="zeta"))
        discovered.return_value = [_advertised(name=None, model="T1")]
        result = await _select(
            hass, await _at_device_list(hass, "zeta", "local:zeta.yaml")
        )

        assert result["title"] == "Light"

    async def test_the_pop_form_names_the_device_by_its_line_in_the_list(
        self,
        hass: HomeAssistant,
        acme: None,
        security: MagicMock,
        discovered: AsyncMock,
    ) -> None:
        """Asked before the node is read, so the list's line is what it goes by."""
        discovered.return_value = [
            _advertised("other", "10.0.0.2", name=None, model="T1"),
            _advertised(name=None, model="T1"),
        ]
        security.ask_device_security.return_value = 1

        result = await _select(
            hass, await _at_device_list(hass, "acme", "local:bulb.yaml")
        )

        assert result["step_id"] == STEP_POP_INPUT
        assert result["description_placeholders"]["device_name"] == "Bulb-T1-2"


class TestMarkdownLiteral:
    """Values filled into a step's text are shown as written."""

    def test_emphasis_marks_are_escaped(self) -> None:
        """A model of ``*`` and a title ending in ``-*`` keep their asterisks."""
        assert markdown_literal("*") == "\\*"
        assert (
            markdown_literal("Espressif › Lightbulb-*") == "Espressif › Lightbulb-\\*"
        )
        assert markdown_literal("my_model") == "my\\_model"

    def test_a_table_cell_is_not_ended_early(self) -> None:
        """A device name with a bar in it stays in its cell of the update table."""
        assert markdown_literal("Lamp | hall") == "Lamp \\| hall"

    def test_plain_text_is_unchanged(self) -> None:
        """Letters, digits, dashes and spaces need no escaping."""
        assert markdown_literal("acme › Bulb-A1") == "acme › Bulb-A1"


class TestOptionsFlow:
    """Changing which product a device resolves against, after it was added."""

    @pytest.fixture
    def entry(self, hass: HomeAssistant) -> MockConfigEntry:
        """An entry bound to the switch product, with another option besides."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_NODE_ID: TEST_NODE_ID,
                CONF_HOST: TEST_HOST,
                CONF_PORT: TEST_PORT,
            },
            options={
                OPTION_PROFILE: {
                    "id": SWITCH_PRODUCT,
                    "source": "builtin",
                    "hash": "x",
                },
                "available_firmware": "1.0",
            },
            unique_id=TEST_NODE_ID,
        )
        entry.add_to_hass(hass)
        return entry

    @pytest.fixture
    def reported(self, hass: HomeAssistant) -> MagicMock:
        """The node's config as the API has it, which the options flow reads."""
        api = MagicMock()
        api.get_reported_config.return_value = (SWITCH_CONFIG, SWITCH_PARAMS)
        domain_data(hass).api = api
        return api

    async def _at_products(self, hass: HomeAssistant, entry: MockConfigEntry) -> Any:
        """Open the options and pick Espressif, landing on its product list."""
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_INIT
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {FIELD_VENDOR: "espressif"}
        )
        assert result["step_id"] == STEP_PROFILE_SELECT
        return result

    async def _answer(self, hass: HomeAssistant, result: Any, user_input: Any) -> Any:
        """Answer the options form being shown."""
        return await hass.config_entries.options.async_configure(
            result["flow_id"], user_input
        )

    async def test_a_device_that_advertised_nothing_rebinds_on_its_types(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """The leniency the entry was added under holds for a rebind."""
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_IDENTITY_ADVERTISED: False}
        )
        reported.get_reported_config.return_value = (
            {**SWITCH_CONFIG, "info": {"model": "led_light"}},
            SWITCH_PARAMS,
        )

        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: SWITCH_KEY}
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY

    async def test_a_device_that_advertised_itself_is_held_to_the_model_on_a_rebind(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """An entry without the flag is judged in full."""
        reported.get_reported_config.return_value = (
            {**SWITCH_CONFIG, "info": {"model": "led_light"}},
            SWITCH_PARAMS,
        )

        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: SWITCH_KEY}
        )

        assert result["step_id"] == STEP_DEVICE_MISMATCH

    async def test_the_product_list_goes_back_to_the_vendors(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """The options flow's product list has the same way back as the config flow's."""
        result = await self._at_products(hass, entry)
        assert _offers_back(result)

        result = await self._answer(hass, result, {FIELD_ACTION: NAV_ACTION_BACK})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_INIT

    async def test_the_options_flow_offers_the_product_list(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """Which product a device resolves against is the one thing to configure."""
        result = await hass.config_entries.options.async_init(entry.entry_id)

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_INIT
        placeholders = result["description_placeholders"] or {}
        assert placeholders["current"] == SWITCH_PRODUCT

        result = await self._answer(hass, result, {FIELD_VENDOR: "espressif"})

        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["description_placeholders"]["current"] == SWITCH_PRODUCT
        assert result["description_placeholders"]["vendor"] == "Espressif"

    async def test_choosing_a_product_rebinds_it(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """Picking a product binds it at once; the other options stay."""
        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: SWITCH_KEY}
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options["available_firmware"] == "1.0"
        binding = binding_of(entry)
        assert binding is not None
        assert binding.id == "espressif/switch"
        store = await async_get_store(hass)
        assert store.get(binding.id, binding.hash) is not None

    def _as_neo(self, hass: HomeAssistant, entry: MockConfigEntry) -> None:
        """Make the entry a RainMaker Neo device's, as the config flow writes one."""
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_PROTOCOL: PROTOCOL_NEO.key,
                CONF_IDENTITY_ADVERTISED: False,
            },
        )

    @pytest.mark.parametrize("neo", [False, True], ids=["classic", "neo"])
    async def test_the_product_is_listed_once_whatever_the_devices_sdk(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        neo: bool,
    ) -> None:
        """The same list for either device: one line a product, no edition named."""
        if neo:
            self._as_neo(hass, entry)

        lines = _lines(await self._at_products(hass, entry))

        assert lines.count("Switch-*") == 1
        assert not [line for line in lines if "Neo" in line]
        assert len(lines) == 36

    @pytest.mark.parametrize(
        ("neo", "picked", "bound"),
        [
            (False, GROUP_CLASSIC, GROUP_CLASSIC),
            (False, GROUP_NEO, GROUP_CLASSIC),
            (True, GROUP_CLASSIC, GROUP_NEO),
            (True, GROUP_NEO, GROUP_NEO),
        ],
    )
    async def test_a_rebind_takes_the_file_for_the_devices_sdk(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        own_config_dir: Path,
        neo: bool,
        picked: str,
        bound: str,
    ) -> None:
        """The entry says which SDK the device is; the product picked gives its file."""
        hashes = _write_plug(own_config_dir, GROUP_CLASSIC, GROUP_NEO)
        key = _plug_key(picked)
        if neo:
            self._as_neo(hass, entry)
            reported.get_reported_config.return_value = (
                classic_node_config(NEO_SWITCH),
                NEO_SWITCH_PARAMS,
            )

        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: key}
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options[OPTION_PROFILE]["id"] == PLUG_PRODUCT
        assert entry.options[OPTION_PROFILE]["hash"] == hashes[bound]

    @pytest.mark.parametrize(
        ("neo", "file"),
        [(True, "acme/classic/bulb.yaml"), (False, "acme/neo/bulb.yaml")],
        ids=["neo-device-classic-product", "classic-device-neo-product"],
    )
    async def test_a_product_with_no_edition_for_the_devices_sdk_is_not_offered(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        own_config_dir: Path,
        neo: bool,
        file: str,
    ) -> None:
        """Neither the product nor, having no other, its vendor is on the lists."""
        _write_profile(own_config_dir, file, _profile(model=MODEL_GENERIC))
        if neo:
            self._as_neo(hass, entry)

        result = await hass.config_entries.options.async_init(entry.entry_id)

        assert _lines(result) == ["Espressif"]
        result = await self._answer(hass, result, {FIELD_VENDOR: "acme"})
        assert result["step_id"] == STEP_INIT
        assert result["errors"] == {"base": ERROR_VENDOR_UNKNOWN}

    @pytest.mark.parametrize(
        ("neo", "file"),
        [(True, "acme/classic/bulb.yaml"), (False, "acme/neo/bulb.yaml")],
        ids=["neo-device-classic-product", "classic-device-neo-product"],
    )
    async def test_a_product_with_no_edition_for_the_devices_sdk_cannot_be_bound(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        own_config_dir: Path,
        neo: bool,
        file: str,
    ) -> None:
        """A product named outright, past the list, is refused and the reason given."""
        _write_profile(own_config_dir, file, _profile(model=MODEL_GENERIC))
        if neo:
            self._as_neo(hass, entry)

        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: f"local:{file}"}
        )

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_DEVICE_MISMATCH
        reason = result["description_placeholders"]["reason"]
        assert "no profile for the firmware" in reason
        assert "Neo" not in reason
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    @pytest.mark.parametrize(
        "config",
        [
            {
                "info": {"model": MODEL_GENERIC},
                "devices": [{"name": "S", "type": "esp.device.switch", "params": []}],
            },
            {**SWITCH_CONFIG, "services": [{"name": "D", "type": "esp.service.x"}]},
            {
                "info": {"model": MODEL_GENERIC},
                "devices": [{"name": "S", "type": "esp.device.switch", "params": []}],
                "services": [{"name": "D", "type": "esp.service.x"}],
            },
        ],
        ids=["missing", "unknown", "both"],
    )
    async def test_an_incomplete_product_still_rebinds(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        config: dict[str, Any],
    ) -> None:
        """Skipped entities and unknown types are logged, not shown as a form."""
        reported.get_reported_config.return_value = (config, {})
        result = await self._answer(
            hass, await self._at_products(hass, entry), {FIELD_PROFILE: SWITCH_KEY}
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert entry.options[OPTION_PROFILE]["id"] == "espressif/switch"

    async def _at_other_vendors_product(
        self, hass: HomeAssistant, entry: MockConfigEntry, own_config_dir: Path
    ) -> Any:
        """Open the options and pick a vendor's product naming another model.

        The node reports ``*``; the product names ``A1``.
        """
        _write_profile(own_config_dir, "bulb.yaml", _profile(model="A1"))
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await self._answer(hass, result, {FIELD_VENDOR: "acme"})
        assert result["step_id"] == STEP_PROFILE_SELECT
        return await self._answer(hass, result, {FIELD_PROFILE: "local:bulb.yaml"})

    async def test_a_product_the_node_is_not_cannot_be_bound(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        own_config_dir: Path,
    ) -> None:
        """Changing to the wrong product is refused the same way as choosing it.

        The node is not the model the product names: rebinding it would leave
        a device with no entities and nothing said about why.
        """
        result = await self._at_other_vendors_product(hass, entry, own_config_dir)

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_DEVICE_MISMATCH
        # The text sets the model in bold; a bare ``*`` would be read as a
        # third emphasis mark and the model shown as a row of asterisks.
        assert result["description_placeholders"]["reported_model"] == "\\*"
        assert result["description_placeholders"]["product"] == "acme › Bulb-A1"

        result = await self._answer(hass, result, {})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_INIT
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    async def test_a_mismatch_read_again_is_shown_again(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        reported: MagicMock,
        own_config_dir: Path,
    ) -> None:
        """The same fetch on the mismatch form leaves the binding alone."""
        result = await self._at_other_vendors_product(hass, entry, own_config_dir)
        assert result["step_id"] == STEP_DEVICE_MISMATCH

        again = await self._answer(hass, result, None)

        assert again["type"] is FlowResultType.FORM
        assert again["step_id"] == STEP_DEVICE_MISMATCH
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    async def test_a_node_that_has_not_reported_is_not_rebound_and_the_flow_aborts_with_node_unread(
        self, hass: HomeAssistant, entry: MockConfigEntry
    ) -> None:
        """No report, nothing to rehearse against: abort on the first step.

        Applying the choice blind would present a device that looks rebound
        and may build nothing, and walking through vendor and product first
        would waste two steps. The flow ends at once saying why; the user
        tries again once the node has reported.
        """
        result = await hass.config_entries.options.async_init(entry.entry_id)

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_NODE_UNREAD
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    async def test_a_rehearsal_that_raises_leaves_the_binding_alone(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """The options flow ends the same way as the config flow: nothing bound."""
        with patch(
            "custom_components.esp_weaver.flows.profile_choice.build_preview",
            side_effect=ValueError("malformed profile"),
        ):
            result = await self._answer(
                hass,
                await self._at_products(hass, entry),
                {FIELD_PROFILE: SWITCH_KEY},
            )

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == ABORT_SUMMARY_FAILED
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT

    async def test_an_unknown_product_is_refused_with_the_list_again(
        self, hass: HomeAssistant, entry: MockConfigEntry, reported: MagicMock
    ) -> None:
        """A stale dropdown must not bind the device to nothing."""
        result = await hass.config_entries.options.async_init(entry.entry_id)

        result = await self._answer(hass, result, {FIELD_VENDOR: "nobody"})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_INIT
        assert result["errors"] == {"base": ERROR_VENDOR_UNKNOWN}

        result = await self._answer(hass, result, {FIELD_VENDOR: "espressif"})
        result = await self._answer(hass, result, {FIELD_PROFILE: "nobody/nothing"})

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == STEP_PROFILE_SELECT
        assert result["errors"] == {"base": ERROR_PROFILE_UNKNOWN}
        assert entry.options[OPTION_PROFILE]["id"] == SWITCH_PRODUCT
