# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test the ESP-Weaver integration setup and unload."""

from collections.abc import Generator
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from aioespweaver.exceptions import DeviceConnectionError
from aioespweaver.specs.protocols import PROTOCOL_CLASSIC, PROTOCOL_NEO
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
import yaml

from custom_components import esp_weaver
from custom_components.esp_weaver import (
    _async_release_owner,
    _get_or_create_api,
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.esp_weaver.const import CONF_NODE_ID, CONF_PROTOCOL, DOMAIN
from custom_components.esp_weaver.data import DomainData, domain_data
from custom_components.esp_weaver.intents import INTENT_NUMBER_SET_VALUE
from custom_components.esp_weaver.profiles import DeviceIdentity
from custom_components.esp_weaver.services import (
    ATTR_FILE,
    ATTR_FILENAME,
    ATTR_OVERWRITE,
    ATTR_PROFILES,
    ATTR_URL,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, SERVICE_RELOAD
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryError,
    ConfigEntryNotReady,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr, intent
from homeassistant.helpers.update_coordinator import UpdateFailed

from .conftest import (
    NODE_PRODUCT_LABEL,
    TEST_DEVICE_NAME,
    TEST_HOST,
    TEST_NODE_ID,
    TEST_PORT,
    create_mock_config_entry,
    node_binding_options,
)

# What a node answers a read with: enough of a config to say what it is made of.
NODE_PROPERTIES: list[dict[str, Any]] = [
    {
        "name": "config",
        "value": json.dumps(
            {
                "node_id": TEST_NODE_ID,
                "devices": [{"name": "Switch", "type": "esp.device.switch"}],
            }
        ).encode(),
    },
    {"name": "params", "value": json.dumps({"Switch": {"Power": True}}).encode()},
]

# What the bound product claims the node is, for the setup helpers called directly.
IDENTITY = DeviceIdentity(
    serial_number=TEST_NODE_ID,
    manufacturer="Espressif",
    model="Switch",
)


@pytest.fixture(autouse=True)
def _entries_can_set_up(node_product_in_store: None) -> None:
    """Every entry here is bound to the test node's product; keep its content stored."""


@contextmanager
def setup_entry_patches(
    hass: HomeAssistant,
    mock_esp_api: MagicMock,
    mock_coordinator: MagicMock,
    mock_event_dispatcher: MagicMock,
) -> Generator[SimpleNamespace]:
    """Provide common patches for setup entry tests.

    The node answers its read, unless the test has said what it answers.
    Yields the stand-ins for forwarding the platforms (``forward``) and for
    the device registry entry (``register_device``).
    """
    if mock_esp_api.read_properties.return_value == []:
        mock_esp_api.read_properties.return_value = NODE_PROPERTIES
    with (
        patch(
            "custom_components.esp_weaver._get_or_create_api",
            new_callable=AsyncMock,
            return_value=mock_esp_api,
        ),
        patch(
            "custom_components.esp_weaver.ESPDataUpdateCoordinator",
            return_value=mock_coordinator,
        ),
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            new_callable=AsyncMock,
        ) as forward,
        # Skip device registry
        patch("custom_components.esp_weaver._register_device") as register_device,
    ):
        yield SimpleNamespace(forward=forward, register_device=register_device)


class TestSetupEntry:
    """Test async_setup_entry."""

    async def test_setup_entry_success(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Test successful setup of config entry."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup_entry(hass, entry)

            assert entry.runtime_data == mock_coordinator

    async def test_the_entities_are_announced_once_the_platforms_listen(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Read first, then the platforms, then the announcement, then a refresh.

        Nothing replays the announcement, so it has to follow the platforms;
        and it is made from what setup already read, not from a second read.
        """
        entry = create_mock_config_entry(mock_config_entry_data)
        order: list[str] = []

        def record(step: str, result: Any = None) -> Any:
            def step_taken(*_: Any, **__: Any) -> Any:
                order.append(step)
                return result

            return step_taken

        mock_esp_api.register_device = AsyncMock(side_effect=record("connect", True))
        mock_esp_api.parse_and_discover_entities = AsyncMock(
            side_effect=record("announce")
        )
        mock_coordinator.async_config_entry_first_refresh = AsyncMock(
            side_effect=record("refresh")
        )

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ) as patched:
            patched.forward.side_effect = record("forward")
            await async_setup_entry(hass, entry)

        assert order == ["connect", "forward", "announce", "refresh"]
        mock_esp_api.register_device.assert_awaited_once_with(
            TEST_NODE_ID, TEST_HOST, TEST_PORT, process_properties=False
        )
        mock_esp_api.read_properties.assert_awaited_once_with(TEST_NODE_ID)
        mock_esp_api.parse_and_discover_entities.assert_awaited_once_with(
            TEST_NODE_ID, NODE_PROPERTIES
        )

    @pytest.mark.parametrize(
        ("options", "reason"),
        [
            ({}, "profile_unbound"),
            (
                {"profile": {"id": "acme/gone", "source": "local", "hash": "0" * 16}},
                "profile_missing",
            ),
        ],
    )
    async def test_an_entry_whose_product_cannot_be_produced_fails_to_set_up(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
        options: dict[str, Any],
        reason: str,
    ) -> None:
        """No binding, or bound content that is gone: the device fails, visibly.

        Nothing is resolved in its place - not a file of the same name, not a
        shipped product. The error names the way out: remove and re-add.
        """
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.options = options

        with (
            setup_entry_patches(
                hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
            ),
            pytest.raises(ConfigEntryError) as caught,
        ):
            await async_setup_entry(hass, entry)

        assert caught.value.translation_key == reason
        assert entry.runtime_data is None


class TestUnloadEntry:
    """Test async_unload_entry."""

    async def test_unload_entry_success(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Unloading an entry unregisters its device and shuts its coordinator down."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator

        # Set up domain data
        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry],
            ),
        ):
            await async_unload_entry(hass, entry)

            mock_esp_api.unregister_device.assert_awaited_once_with(TEST_NODE_ID)
            mock_coordinator.async_shutdown.assert_awaited_once()

    async def test_unload_entry_platform_failure(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_coordinator: MagicMock,
    ) -> None:
        """A platform that does not unload stops the teardown where it is."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=False,
            ),
            pytest.raises(ConfigEntryError),
        ):
            await async_unload_entry(hass, entry)

        # The entities are still there, so what they read has to be as well.
        mock_coordinator.async_shutdown.assert_not_called()


class TestDeviceRegistration:
    """Test device registration."""

    async def test_device_registered_on_setup(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Test device is registered in device registry on setup."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.read_properties.return_value = NODE_PROPERTIES

        mock_device_registry = MagicMock()

        with (
            patch(
                "custom_components.esp_weaver._get_or_create_api",
                new_callable=AsyncMock,
                return_value=mock_esp_api,
            ),
            patch(
                "custom_components.esp_weaver.ESPDataUpdateCoordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                hass.config_entries,
                "async_forward_entry_setups",
                new_callable=AsyncMock,
            ),
            patch(
                "custom_components.esp_weaver.dr.async_get",
                return_value=mock_device_registry,
            ),
        ):
            await async_setup_entry(hass, entry)

            # Registered with the serial number and the product picked: the
            # model id and firmware version are the node's, read by the
            # coordinator.
            mock_device_registry.async_get_or_create.assert_called_once()
            call_kwargs = mock_device_registry.async_get_or_create.call_args[1]
            assert call_kwargs["identifiers"] == {(DOMAIN, TEST_NODE_ID)}
            assert call_kwargs["name"] == TEST_DEVICE_NAME
            assert call_kwargs["serial_number"] == TEST_NODE_ID
            assert call_kwargs["manufacturer"] == "Espressif"
            assert call_kwargs["model"] == NODE_PRODUCT_LABEL
            assert not {"model_id", "sw_version"} & call_kwargs.keys()


class TestDeviceRemoval:
    """Deleting a device from the UI, which only an offline device allows.

    A device that still answers would be rediscovered on the next poll, so
    removing it would look like it had not worked.
    """

    def _device_entry(self) -> MagicMock:
        """Return a device registry entry for the node under test."""
        device_entry = MagicMock(spec=dr.DeviceEntry)
        device_entry.identifiers = {(DOMAIN, TEST_NODE_ID)}
        return device_entry

    async def test_an_offline_device_can_be_removed(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
    ) -> None:
        """Test removal is allowed once the node has stopped answering."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.is_device_available_async = AsyncMock(return_value=False)
        domain_data(hass).api = mock_esp_api

        result = await esp_weaver.async_remove_config_entry_device(
            hass, entry, self._device_entry()
        )

        mock_esp_api.is_device_available_async.assert_called_once_with(TEST_NODE_ID)
        assert result is True

    async def test_an_online_device_is_kept(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
    ) -> None:
        """Test a node that still answers refuses to be removed."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.is_device_available_async = AsyncMock(return_value=True)
        domain_data(hass).api = mock_esp_api

        result = await esp_weaver.async_remove_config_entry_device(
            hass, entry, self._device_entry()
        )

        assert result is False

    @pytest.mark.parametrize("started", [True, False], ids=["no_api", "domain_absent"])
    async def test_removal_is_allowed_when_nothing_can_be_asked(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        started: bool,
    ) -> None:
        """Test an unanswerable question does not trap the device in the UI."""
        entry = create_mock_config_entry(mock_config_entry_data)
        hass.data.pop(DOMAIN, None)
        if started:
            domain_data(hass)

        result = await esp_weaver.async_remove_config_entry_device(
            hass, entry, self._device_entry()
        )

        assert result is True


class TestReloadProfilesService:
    """The service that re-reads the profile files."""

    def test_the_name_is_the_one_reload_all_sweeps(self) -> None:
        """Developer tools calls the service named `reload` on every domain."""
        assert SERVICE_RELOAD == "reload"

    async def test_loading_the_integration_is_enough_to_get_the_service(
        self, hass: HomeAssistant
    ) -> None:
        """It is the integration's, not a device's, and outlives every entry."""
        assert await async_setup(hass, {})

        assert hass.services.has_service(DOMAIN, SERVICE_RELOAD)

    async def test_the_intent_is_registered_once_for_the_run(
        self, hass: HomeAssistant
    ) -> None:
        """An intent cannot be unregistered, and registering it twice warns."""
        assert await async_setup(hass, {})

        assert INTENT_NUMBER_SET_VALUE in {
            handler.intent_type for handler in intent.async_get(hass)
        }

    def test_every_action_is_described_wherever_it_is_declared(self) -> None:
        """An action named in one file and not the other is half an action."""
        component = Path(esp_weaver.__file__).parent

        declared = yaml.safe_load((component / "services.yaml").read_text())
        described = json.loads((component / "strings.json").read_text())["services"]

        assert set(declared) == set(described)
        assert SERVICE_RELOAD in declared

        for name, body in declared.items():
            assert set(body["fields"]) == set(described[name]["fields"]), name

        assert set(declared[SERVICE_RELOAD]["fields"]) == {
            ATTR_URL,
            ATTR_FILENAME,
            ATTR_OVERWRITE,
        }

    async def test_calling_it_rereads_the_profiles(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A fresh catalog is the whole point of calling it."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)
            before = domain_data(hass).catalog

            with patch.object(
                hass.config_entries, "async_loaded_entries", return_value=[]
            ):
                await hass.services.async_call(DOMAIN, SERVICE_RELOAD, blocking=True)

            assert domain_data(hass).catalog is not before

    async def test_it_reloads_the_entries_so_entities_follow(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """New profiles only reach the user once entities are rebuilt."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)

            with (
                patch.object(
                    hass.config_entries, "async_loaded_entries", return_value=[entry]
                ),
                patch.object(
                    hass.config_entries, "async_reload", new_callable=AsyncMock
                ) as reload,
            ):
                await hass.services.async_call(DOMAIN, SERVICE_RELOAD, blocking=True)

            reload.assert_awaited_once_with(entry.entry_id)

    async def test_a_non_admin_cannot_call_it(
        self, hass: HomeAssistant, hass_read_only_user: MockUser
    ) -> None:
        """It fetches a URL of the caller's choosing and writes the answer.

        Only enforced for signed-in users; automations are unaffected.
        """
        assert await async_setup(hass, {})

        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_RELOAD,
                blocking=True,
                context=Context(user_id=hass_read_only_user.id),
            )


class TestReloadWithAUrl:
    """The same action, given a URL, fetches a profile before reloading."""

    async def test_a_plain_reload_downloads_nothing(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """The reload-all-YAML button calls this with no data at all."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)

            with (
                patch(
                    "custom_components.esp_weaver.services.async_import_profile",
                    new_callable=AsyncMock,
                ) as importer,
                patch.object(
                    hass.config_entries, "async_loaded_entries", return_value=[]
                ),
            ):
                result = await hass.services.async_call(
                    DOMAIN, SERVICE_RELOAD, blocking=True, return_response=True
                )

            importer.assert_not_awaited()
            # No file was written, so no path to report - just what is loaded.
            assert result is not None
            assert ATTR_FILE not in result
            profiles = result[ATTR_PROFILES]
            assert isinstance(profiles, list)
            assert "espressif/switch" in profiles

    async def test_it_imports_then_applies_and_returns_the_path(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A file that landed but was not applied looks like nothing happened."""
        entry = create_mock_config_entry(mock_config_entry_data)
        url = "https://example.com/acme.yaml"

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)
            before = domain_data(hass).catalog

            with (
                patch(
                    "custom_components.esp_weaver.services.async_import_profile",
                    new_callable=AsyncMock,
                    return_value=Path("/config/esp_weaver/acme.yaml"),
                ) as importer,
                patch.object(
                    hass.config_entries, "async_loaded_entries", return_value=[]
                ),
            ):
                result = await hass.services.async_call(
                    DOMAIN,
                    SERVICE_RELOAD,
                    {ATTR_URL: url},
                    blocking=True,
                    return_response=True,
                )

            importer.assert_awaited_once_with(hass, url, None, False)
            assert result is not None
            assert result[ATTR_FILE] == "/config/esp_weaver/acme.yaml"
            assert domain_data(hass).catalog is not before

    async def test_something_that_is_not_a_url_is_refused_up_front(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A local path is the mistake to expect, and it is not fetchable."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)

            with pytest.raises(probatio.Invalid):
                await hass.services.async_call(
                    DOMAIN,
                    SERVICE_RELOAD,
                    {ATTR_URL: "/home/pi/acme.yaml"},
                    blocking=True,
                )

    async def test_a_filename_without_a_url_is_a_half_filled_form(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Reloading anyway would look like the import worked."""
        entry = create_mock_config_entry(mock_config_entry_data)

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup(hass, {})
            await async_setup_entry(hass, entry)

            with pytest.raises(
                ServiceValidationError, match="reload_filename_without_url"
            ):
                await hass.services.async_call(
                    DOMAIN,
                    SERVICE_RELOAD,
                    {ATTR_FILENAME: "acme.yaml"},
                    blocking=True,
                )


class TestIntegrationCleanup:
    """Test integration cleanup when all entries are removed."""

    async def test_cleanup_on_last_entry_unload(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test API cleanup when last entry is unloaded."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator

        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry],  # Only this entry exists
            ),
        ):
            await async_unload_entry(hass, entry)

            # API should be cleaned up
            mock_esp_api.cleanup.assert_called_once()
            # Domain data should be removed
            assert DOMAIN not in hass.data

    async def test_unloading_one_of_several_forgets_only_its_own_binding(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """The other device's bookkeeping, and the shared API, stay put."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator
        other = create_mock_config_entry(entry_id="other", unique_id="other_node")

        data = domain_data(hass)
        data.api = mock_esp_api
        data.api_owners = {entry.entry_id, other.entry_id}
        data.loaded_bindings = {entry.entry_id: None, "other": None}

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries, "async_entries", return_value=[entry, other]
            ),
        ):
            await async_unload_entry(hass, entry)

        assert domain_data(hass).loaded_bindings == {"other": None}
        # The other device is still set up, so its API is left alone.
        mock_esp_api.cleanup.assert_not_called()

    async def test_the_services_survive_the_last_device_going_away(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Deleting a device left no way to fix a profile and add it back."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator
        await async_setup(hass, {})
        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(hass.config_entries, "async_entries", return_value=[entry]),
        ):
            await async_unload_entry(hass, entry)

        assert hass.services.has_service(DOMAIN, SERVICE_RELOAD)
        assert INTENT_NUMBER_SET_VALUE in {
            handler.intent_type for handler in intent.async_get(hass)
        }

    async def test_no_cleanup_with_remaining_entries(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Test no cleanup when other entries remain."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator

        other_entry = create_mock_config_entry(
            entry_id="other_entry",
            unique_id="other_node",
        )

        data = domain_data(hass)
        data.api = mock_esp_api
        data.api_owners = {entry.entry_id, other_entry.entry_id}

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry, other_entry],  # Multiple entries
            ),
        ):
            await async_unload_entry(hass, entry)

            # API should NOT be cleaned up
            mock_esp_api.cleanup.assert_not_called()
            # Domain data should still exist
            assert DOMAIN in hass.data

    async def test_an_entry_waiting_for_its_node_keeps_the_api(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Its node is listened for on the browser the API holds."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator
        retrying = create_mock_config_entry(entry_id="retrying", unique_id="other")
        retrying.state = ConfigEntryState.SETUP_RETRY

        data = domain_data(hass)
        data.api = mock_esp_api
        data.api_owners = {entry.entry_id, retrying.entry_id}

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry, retrying],
            ),
        ):
            await async_unload_entry(hass, entry)

        mock_esp_api.cleanup.assert_not_called()
        assert DOMAIN in hass.data

    async def test_an_entry_that_failed_for_good_does_not_keep_the_api(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """Nothing is tried again for it; the last loaded one cleans up."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator
        failed = create_mock_config_entry(entry_id="failed", unique_id="other")
        failed.state = ConfigEntryState.SETUP_ERROR

        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry, failed],
            ),
        ):
            await async_unload_entry(hass, entry)

        mock_esp_api.cleanup.assert_called_once()

    async def test_the_coordinator_stops_before_its_device_is_forgotten(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
    ) -> None:
        """A reconnection still running must not find the registry emptied."""
        entry = create_mock_config_entry(mock_config_entry_data)
        entry.runtime_data = mock_coordinator
        order: list[str] = []
        mock_coordinator.async_shutdown = AsyncMock(
            side_effect=lambda: order.append("shutdown")
        )
        mock_esp_api.unregister_device = AsyncMock(
            side_effect=lambda _node: order.append("unregister")
        )

        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(hass.config_entries, "async_entries", return_value=[entry]),
        ):
            await async_unload_entry(hass, entry)

        assert order == ["shutdown", "unregister"]


class TestANodeThatDoesNotAnswer:
    """Setup reads the node first, and leaves the entry to be retried if it cannot."""

    @staticmethod
    async def _fails(
        hass: HomeAssistant,
        entry: MagicMock,
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> ConfigEntryNotReady:
        """Run a setup that is expected to be left for a retry, and return why."""
        with (
            setup_entry_patches(
                hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
            ) as patched,
            pytest.raises(ConfigEntryNotReady) as caught,
        ):
            await async_setup_entry(hass, entry)
        patched.forward.assert_not_awaited()
        return caught.value

    @pytest.mark.parametrize(
        "outcome",
        [
            AsyncMock(return_value=False),
            AsyncMock(side_effect=TimeoutError()),
            AsyncMock(side_effect=DeviceConnectionError("Network unreachable")),
        ],
        ids=["refused", "timeout", "connection"],
    )
    async def test_a_node_that_cannot_be_reached_is_retried(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
        outcome: AsyncMock,
    ) -> None:
        """However the connection fails, nothing is built on it."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = outcome
        mock_esp_api.find_node = AsyncMock(return_value=None)

        err = await self._fails(
            hass, entry, mock_esp_api, mock_coordinator, mock_event_dispatcher
        )

        assert err.translation_key == "node_unreachable"
        assert err.translation_placeholders == {
            "device": TEST_DEVICE_NAME,
            "host": TEST_HOST,
            "port": str(TEST_PORT),
        }
        assert entry.runtime_data is None
        mock_esp_api.parse_and_discover_entities.assert_not_awaited()
        mock_coordinator.async_config_entry_first_refresh.assert_not_awaited()
        # No listener either: a failed setup would never take it off again.
        entry.add_update_listener.assert_not_called()
        assert entry.entry_id not in domain_data(hass).loaded_bindings

    async def test_a_node_that_cannot_be_asked_is_retried(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A session that opens and then answers nothing is no better."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.read_properties = AsyncMock(return_value=None)
        mock_esp_api.find_node = AsyncMock(return_value=None)

        err = await self._fails(
            hass, entry, mock_esp_api, mock_coordinator, mock_event_dispatcher
        )

        assert err.translation_key == "node_unreachable"

    @pytest.mark.parametrize(
        "properties",
        [
            [{"name": "params", "value": b'{"Switch": {"Power": true}}'}],
            [{"name": "config", "value": b'{"node_id": "x"}'}],
            [{"name": "config", "value": b"not json"}],
        ],
        ids=["no config", "no devices", "unreadable"],
    )
    async def test_a_node_that_does_not_say_what_it_is_is_retried(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
        properties: list[dict[str, Any]],
    ) -> None:
        """An answer with no object model in it gives no entities to build."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.read_properties = AsyncMock(return_value=properties)

        err = await self._fails(
            hass, entry, mock_esp_api, mock_coordinator, mock_event_dispatcher
        )

        assert err.translation_key == "node_unread"
        # It answered where it was expected, so there is nowhere else to look.
        mock_esp_api.find_node.assert_not_called()

    async def test_the_session_is_closed_and_the_browser_kept(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A failed setup is not unloaded, so it closes its own session.

        The browser is what hears the node come back, and stays.
        """
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = AsyncMock(return_value=False)
        mock_esp_api.find_node = AsyncMock(return_value=None)

        with patch.object(hass.config_entries, "async_entries", return_value=[entry]):
            await self._fails(
                hass, entry, mock_esp_api, mock_coordinator, mock_event_dispatcher
            )

        mock_esp_api.unregister_device.assert_awaited_once_with(TEST_NODE_ID)
        mock_esp_api.cleanup.assert_not_awaited()
        # The profile caches are kept for the retry.
        assert domain_data(hass).catalog is not None

    async def test_a_session_that_will_not_close_does_not_hide_the_reason(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """The entry is still left for a retry, not failed for good."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = AsyncMock(return_value=False)
        mock_esp_api.find_node = AsyncMock(return_value=None)
        mock_esp_api.unregister_device = AsyncMock(
            side_effect=DeviceConnectionError("gone")
        )

        err = await self._fails(
            hass, entry, mock_esp_api, mock_coordinator, mock_event_dispatcher
        )

        assert err.translation_key == "node_unreachable"


class TestANodeThatMoved:
    """A node not at its entry's address is looked for where it announces itself."""

    MOVED = ("192.168.1.77", 8081)

    async def test_it_is_set_up_where_it_announces_itself(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """The address that worked is kept, and the device page points at it."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = AsyncMock(side_effect=[False, True])
        mock_esp_api.find_node = AsyncMock(return_value=self.MOVED)

        def update(entry: MagicMock, *, data: dict[str, Any]) -> None:
            entry.data = data

        with (
            setup_entry_patches(
                hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
            ) as patched,
            patch.object(
                hass.config_entries, "async_update_entry", side_effect=update
            ) as updated,
            patch.object(hass.config_entries, "async_reload") as reloaded,
        ):
            await async_setup_entry(hass, entry)
            await hass.async_block_till_done()
            patched.register_device.assert_called_once()

        assert [
            call.args[1:] for call in mock_esp_api.register_device.await_args_list
        ] == [
            (TEST_HOST, TEST_PORT),
            self.MOVED,
        ]
        updated.assert_called_once()
        assert entry.data[CONF_HOST] == self.MOVED[0]
        assert entry.data[CONF_PORT] == self.MOVED[1]
        assert entry.data[CONF_NODE_ID] == TEST_NODE_ID
        # The address is not the binding: writing it sets nothing up again.
        reloaded.assert_not_called()

    async def test_a_node_announcing_the_same_address_is_not_tried_twice(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """An announcement that agrees with the entry says nothing new."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = AsyncMock(return_value=False)
        mock_esp_api.find_node = AsyncMock(return_value=(TEST_HOST, TEST_PORT))

        with (
            setup_entry_patches(
                hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
            ),
            pytest.raises(ConfigEntryNotReady),
        ):
            await async_setup_entry(hass, entry)

        mock_esp_api.register_device.assert_awaited_once()

    async def test_an_announced_address_that_does_not_answer_is_not_kept(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """A stale record must not overwrite the address the entry holds."""
        entry = create_mock_config_entry(mock_config_entry_data)
        mock_esp_api.register_device = AsyncMock(return_value=False)
        mock_esp_api.find_node = AsyncMock(return_value=self.MOVED)

        with (
            setup_entry_patches(
                hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
            ),
            patch.object(hass.config_entries, "async_update_entry") as updated,
            pytest.raises(ConfigEntryNotReady) as caught,
        ):
            await async_setup_entry(hass, entry)

        assert mock_esp_api.register_device.await_count == 2
        updated.assert_not_called()
        assert caught.value.translation_placeholders is not None
        assert caught.value.translation_placeholders["host"] == TEST_HOST


class TestSetupEntryEdgeCases:
    """Test async_setup_entry edge cases."""

    async def test_setup_entry_first_refresh_update_failed(
        self,
        hass: HomeAssistant,
        mock_config_entry_data: dict[str, Any],
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Test handling of UpdateFailed during first refresh."""
        entry = create_mock_config_entry(mock_config_entry_data)

        mock_coordinator.async_config_entry_first_refresh = AsyncMock(
            side_effect=UpdateFailed("Device offline")
        )

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup_entry(hass, entry)

        # Setup ran to its end, where the running binding is recorded.
        assert entry.entry_id in domain_data(hass).loaded_bindings


class TestGetOrCreateApi:
    """Test _get_or_create_api function."""

    async def test_get_existing_api(
        self,
        hass: HomeAssistant,
        mock_esp_api: MagicMock,
    ) -> None:
        """Test getting existing API from domain data."""
        data = DomainData(api=mock_esp_api)

        result = await _get_or_create_api(hass, data)

        assert result == mock_esp_api

    async def test_create_new_api(
        self,
        hass: HomeAssistant,
    ) -> None:
        """Test creating new API when none exists."""
        data = DomainData()

        with patch("custom_components.esp_weaver.ESPWeaverApi") as mock_api_class:
            mock_api_instance = MagicMock()
            mock_api_class.return_value = mock_api_instance

            result = await _get_or_create_api(hass, data)

            assert result == mock_api_instance
            assert data.api == mock_api_instance

    async def test_the_api_resolves_each_node_against_its_own_entry(
        self, hass: HomeAssistant
    ) -> None:
        """The product a node is bound to is the one its entities come from."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="bound",
            data={CONF_HOST: TEST_HOST, CONF_PORT: TEST_PORT, CONF_NODE_ID: "bound"},
            options=node_binding_options(),
        )
        entry.add_to_hass(hass)
        orphan = MockConfigEntry(
            domain=DOMAIN,
            unique_id="orphan",
            data={CONF_HOST: TEST_HOST, CONF_PORT: TEST_PORT, CONF_NODE_ID: "orphan"},
            options={"profile": {"id": "acme/gone", "source": "local", "hash": "x"}},
        )
        orphan.add_to_hass(hass)
        # A lightbulb, which the bound entry's product declares.
        light = {
            "devices": [
                {
                    "name": "Light",
                    "type": "esp.device.lightbulb",
                    "params": [
                        {
                            "name": "Power",
                            "type": "esp.param.power",
                            "data_type": "bool",
                            "properties": ["read", "write"],
                        }
                    ],
                }
            ]
        }

        with patch("custom_components.esp_weaver.ESPWeaverApi") as mock_api_class:
            await _get_or_create_api(hass, DomainData())
            resolve = mock_api_class.call_args.kwargs["resolve_bindings"]

            bound = await resolve("bound", light, {})
            unknown = await resolve("nobody", light, {})
            # Its setup already failed on the same error; a report that still
            # arrives announces nothing rather than resolving against a stand-in.
            orphaned = await resolve("orphan", light, {})

        assert [binding.key for binding in bound] == ["lightbulb"]
        assert unknown == []
        assert orphaned == []

    async def test_the_api_is_told_each_nodes_protocol_from_its_entry(
        self, hass: HomeAssistant
    ) -> None:
        """Only an entry that says Neo is Neo; every older entry says nothing."""
        for node_id, extra in (
            ("old", {}),
            ("neo", {CONF_PROTOCOL: "neo"}),
            ("classic", {CONF_PROTOCOL: "classic"}),
            # Written by a later version this one does not know: not guessed at.
            ("future", {CONF_PROTOCOL: "something-else"}),
        ):
            MockConfigEntry(
                domain=DOMAIN,
                unique_id=node_id,
                data={
                    CONF_HOST: TEST_HOST,
                    CONF_PORT: TEST_PORT,
                    CONF_NODE_ID: node_id,
                    **extra,
                },
            ).add_to_hass(hass)

        with patch("custom_components.esp_weaver.ESPWeaverApi") as mock_api_class:
            await _get_or_create_api(hass, DomainData())
            device_protocol = mock_api_class.call_args.kwargs["device_protocol"]

        assert device_protocol("old") is PROTOCOL_CLASSIC
        assert device_protocol("neo") is PROTOCOL_NEO
        assert device_protocol("classic") is PROTOCOL_CLASSIC
        assert device_protocol("future") is PROTOCOL_CLASSIC
        # A node with no entry at all, as during removal.
        assert device_protocol("nobody") is PROTOCOL_CLASSIC


class TestReleaseOwner:
    """Test _async_release_owner function."""

    async def test_release_last_owner_with_api(
        self,
        hass: HomeAssistant,
        mock_esp_api: MagicMock,
    ) -> None:
        """Test releasing the last owner drops domain data and cleans up the API."""
        data = domain_data(hass)
        data.api = mock_esp_api
        data.api_owners.add("entry_1")

        await _async_release_owner(hass, "entry_1")

        mock_esp_api.cleanup.assert_called_once()
        assert DOMAIN not in hass.data

    async def test_release_last_owner_without_api(
        self,
        hass: HomeAssistant,
    ) -> None:
        """Test releasing the last owner handles None API gracefully."""
        data = domain_data(hass)
        data.api_owners.add("entry_1")

        await _async_release_owner(hass, "entry_1")

        assert DOMAIN not in hass.data

    async def test_release_owner_keeps_api_while_another_entry_owns_it(
        self,
        hass: HomeAssistant,
        mock_esp_api: MagicMock,
    ) -> None:
        """Test releasing one owner keeps the shared API until the last leaves."""
        data = domain_data(hass)
        data.api = mock_esp_api
        data.api_owners.update({"entry_1", "entry_2"})

        await _async_release_owner(hass, "entry_1")

        mock_esp_api.cleanup.assert_not_called()
        assert DOMAIN in hass.data
        assert data.api_owners == {"entry_2"}


class TestUnloadEntryErrorPaths:
    """Test error paths in async_unload_entry."""

    async def test_unload_entry_unregister_error(
        self,
        hass: HomeAssistant,
        mock_esp_api: MagicMock,
    ) -> None:
        """Test unload handles unregister_device error."""
        entry = create_mock_config_entry(
            data={CONF_NODE_ID: TEST_NODE_ID},
        )

        mock_coordinator = MagicMock()
        mock_coordinator.async_shutdown = AsyncMock()
        entry.runtime_data = mock_coordinator

        mock_esp_api.unregister_device = AsyncMock(
            side_effect=DeviceConnectionError("disconnect error")
        )
        mock_esp_api.cleanup = AsyncMock()

        domain_data(hass).api = mock_esp_api

        with (
            patch.object(
                hass.config_entries,
                "async_unload_platforms",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch.object(
                hass.config_entries,
                "async_entries",
                return_value=[entry],
            ),
        ):
            await async_unload_entry(hass, entry)

        mock_coordinator.async_shutdown.assert_called_once()
        mock_esp_api.cleanup.assert_called_once()


class TestFirstRefreshNotReady:
    """A first refresh that fails after the platforms are forwarded."""

    async def test_local_device_first_refresh_not_ready(
        self,
        hass: HomeAssistant,
        mock_esp_api: MagicMock,
        mock_coordinator: MagicMock,
        mock_event_dispatcher: MagicMock,
    ) -> None:
        """Test local device setup handles ConfigEntryNotReady gracefully."""
        entry = create_mock_config_entry(
            data={
                CONF_HOST: TEST_HOST,
                CONF_PORT: TEST_PORT,
                CONF_NODE_ID: TEST_NODE_ID,
            },
        )

        mock_coordinator.async_config_entry_first_refresh = AsyncMock(
            side_effect=ConfigEntryNotReady("not ready")
        )

        with setup_entry_patches(
            hass, mock_esp_api, mock_coordinator, mock_event_dispatcher
        ):
            await async_setup_entry(hass, entry)

        # Setup ran to its end, where the running binding is recorded.
        assert entry.entry_id in domain_data(hass).loaded_bindings
