# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for the shipped products, the profiles read off disk and the catalog."""

from collections import Counter
import itertools
from pathlib import Path
from typing import Any

from aioespweaver.profiles import loader as library_loader
from aioespweaver.profiles.index import neo_id_problem
from aioespweaver.profiles.loader import (
    SERVICE_LAYER_FILE,
    SERVICE_LAYER_PATH,
    load_service_layer,
)
from aioespweaver.profiles.product import (
    GROUP_CLASSIC,
    GROUP_NEO,
    PROFILE_GROUPS,
    SOURCE_BUILTIN,
    SOURCE_LOCAL,
    ProductCandidate,
)
from aioespweaver.profiles.registry import ProfileRegistry
from aioespweaver.profiles.schema import (
    IMPLEMENTED_PLATFORMS,
    MODEL_GENERIC,
    DeviceProfile,
    EntitySpec,
    parse_profile,
    parse_profile_document,
    profile_blocks,
    validate_profile,
    validate_service_layer,
)
import pytest
import yaml

from custom_components.esp_weaver.const import DOMAIN
from custom_components.esp_weaver.profiles import loader as loader_module
from custom_components.esp_weaver.profiles.catalog import (
    async_get_catalog,
    async_refresh_catalog,
)
from custom_components.esp_weaver.profiles.loader import (
    BUILTIN_VENDOR,
    CUSTOM_PROFILE_DIR,
    PROFILE_DIR,
    builtin_registry,
    scan_builtin,
    scan_local,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from tests.conftest import shipped_registry
from tests.profiles.neo_names import NEO_PARAM_IDS, NEO_RENAMED_PRODUCTS


def _shipped_path(filename: str) -> Path:
    """Return where a shipped file is: a product by its vendor, or the service layer."""
    return (
        SERVICE_LAYER_PATH if filename == SERVICE_LAYER_FILE else PROFILE_DIR / filename
    )


def _shipped_profiles() -> list[str]:
    """Return the profile files that ship: the service layer and every product."""
    return sorted(
        [
            SERVICE_LAYER_FILE,
            *(str(p.relative_to(PROFILE_DIR)) for p in PROFILE_DIR.rglob("*.yaml")),
        ]
    )


# Every profile that ships: the service layer and the products under
# espressif/classic/ and espressif/neo/.
ALL_PROFILE_FILES = _shipped_profiles()

# The device types Espressif ships a product for: the 19 standard RainMaker
# devices with defined entities and the 16 esp_weaver extensions. Each has two
# products, one for classic RainMaker devices and one for RainMaker Neo
# devices. ``esp.device.other`` and ``esp.device.thread-br`` have no entities
# and are deliberately not products users can select. A node of several types
# needs a profile declaring exactly those, which no shipped product does.
STANDARD_TYPES = [
    "esp.device.switch",
    "esp.device.lightbulb",
    "esp.device.light",
    "esp.device.fan",
    "esp.device.temperature-sensor",
    "esp.device.outlet",
    "esp.device.plug",
    "esp.device.socket",
    "esp.device.lock",
    "esp.device.blinds-internal",
    "esp.device.blinds-external",
    "esp.device.garage-door",
    "esp.device.garage-door-lock",
    "esp.device.speaker",
    "esp.device.air-conditioner",
    "esp.device.thermostat",
    "esp.device.tv",
    "esp.device.washer",
    "esp.device.zigbee_gateway",
]
EXTENDED_TYPES = [
    "esp.device.sensor",
    "esp.device.binary-sensor",
    "esp.device.humidity-sensor",
    "esp.device.event",
    "esp.device.alarm-panel",
    "esp.device.siren",
    "esp.device.valve",
    "esp.device.humidifier",
    "esp.device.vacuum",
    "esp.device.lawn-mower",
    "esp.device.remote-control",
    "esp.device.water-heater-control",
    "esp.device.imu-gesture",
    "esp.device.interactive-input",
    "esp.device.low-power-sleep",
    "esp.device.battery-energy",
]
SHIPPED_TYPES = [*STANDARD_TYPES, *EXTENDED_TYPES]


def _product_for(device_type: str) -> str:
    """Return the id of the shipped product for a device type, in either set."""
    name = device_type.removeprefix("esp.device.").replace("-", "_")
    return f"{BUILTIN_VENDOR}/{name}"


SHIPPED_PRODUCTS = {_product_for(t) for t in SHIPPED_TYPES}


def _minimal_profile(
    device_type: str,
    entity_name: str = "State",
    device_name: str | None = None,
) -> dict[str, Any]:
    """Build the smallest valid profile document."""
    device: dict[str, Any] = {"type": device_type}
    if device_name is not None:
        device["name"] = device_name
    return {
        "version": 1,
        "model": "T1",
        "vendor": "acme",
        "product": "thing",
        "devices": [
            {
                **device,
                "entities": [
                    {
                        "platform": "switch",
                        "name": entity_name,
                        "key": "state",
                        "attributes": {
                            "state": {
                                "param": "Power",
                                "data_type": "bool",
                                "properties": ["read", "write"],
                            }
                        },
                    }
                ],
            }
        ],
    }


def _implemented_entities(
    registry: ProfileRegistry,
    device_type: str,
    device_name: str | None = None,
) -> list[EntitySpec]:
    """Mirror the filter the resolver applies before it builds a binding."""
    profile = registry.get_device(device_type, device_name)
    if profile is None:
        return []
    return [entity for entity in profile.entities if entity.implemented]


def _device(
    device_type: str, source: str, entity_name: str, name: str | None = None
) -> DeviceProfile:
    """Return one validated device block as a profile."""
    doc = validate_profile(_minimal_profile(device_type, entity_name, name), source)
    return DeviceProfile.from_dict(doc["devices"][0], source)


class TestShippedFiles:
    """Every file that ships, read as written."""

    @pytest.mark.parametrize("filename", ALL_PROFILE_FILES)
    def test_shipped_profiles_validate(self, filename: str) -> None:
        """Every profile on disk parses and validates, offered or not."""
        path = _shipped_path(filename)
        assert path.is_file(), f"{filename} is missing"
        validate = (
            validate_service_layer
            if filename == SERVICE_LAYER_FILE
            else validate_profile
        )
        validate(yaml.safe_load(path.read_text(encoding="utf-8")), filename)

    def test_every_shipped_entity_declares_a_key(self) -> None:
        """No shipped entity may rely on a generated key."""
        for filename in ALL_PROFILE_FILES:
            data = yaml.safe_load(_shipped_path(filename).read_text(encoding="utf-8"))
            for section in ("devices", "services"):
                for device in data.get(section) or []:
                    for entity in device["entities"]:
                        assert entity.get("key"), (
                            f"{filename} / {device['type']} / {entity['name']}"
                        )

    def test_keys_are_unique_within_a_device_type(self) -> None:
        """Two entities of one device type sharing a key would overwrite."""
        for filename in ALL_PROFILE_FILES:
            data = yaml.safe_load(_shipped_path(filename).read_text(encoding="utf-8"))
            for section in ("devices", "services"):
                for device in data.get(section) or []:
                    keys = [e["key"] for e in device["entities"]]
                    assert len(keys) == len(set(keys)), (
                        f"{filename} / {device['type']} has duplicate keys"
                    )


class TestShippedProducts:
    """What Espressif ships, and how the pieces agree with each other."""

    def test_every_shipped_file_is_a_product_or_the_service_layer(self) -> None:
        """Nothing ships that the loader would not offer."""
        products, problems = scan_builtin(SOURCE_BUILTIN)

        assert problems == []
        assert {p.id for p in products} == SHIPPED_PRODUCTS
        # One file for each RainMaker SDK, under the one id.
        assert Counter(p.id for p in products) == dict.fromkeys(SHIPPED_PRODUCTS, 2)
        assert set(ALL_PROFILE_FILES) == {
            SERVICE_LAYER_FILE,
            *(p.location for p in products),
        }

    def test_shipped_products_carry_their_identity_and_a_label(self) -> None:
        """A file that had to be named after its path would break when moved."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        for candidate in products:
            assert candidate.content is not None
            assert candidate.content["vendor"] == BUILTIN_VENDOR
            assert candidate.content["product"] == candidate.product
            assert candidate.label != candidate.id
            assert candidate.localized_vendor("en") == "Espressif"
            assert candidate.localized_vendor("zh-Hans") == "乐鑫"
            assert candidate.source == SOURCE_BUILTIN

    def test_the_service_layer_holds_the_ten_standard_services(self) -> None:
        """Every RainMaker node has these, so every product gets them."""
        layer = load_service_layer()

        assert sorted(s.type for s in layer) == [
            "esp.service.connectivity",
            "esp.service.groups",
            "esp.service.local_control",
            "esp.service.ota",
            "esp.service.rmaker-controller",
            "esp.service.rmaker-user-auth",
            "esp.service.scenes",
            "esp.service.schedule",
            "esp.service.system",
            "esp.service.time",
        ]

    def test_no_shipped_product_declares_a_service(self) -> None:
        """The layer is the one place services are mapped; the products defer."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        for candidate in products:
            assert candidate.content is not None
            assert candidate.content["services"] == [], candidate.id

    @pytest.mark.parametrize("group", sorted(PROFILE_GROUPS))
    def test_the_shipped_products_cover_the_standard_and_extended_types(
        self, group: str
    ) -> None:
        """19 useful standard devices and 16 esp_weaver extensions, in either set."""
        products, _ = scan_builtin(SOURCE_BUILTIN)

        declared = [
            block["type"]
            for candidate in products
            if candidate.content is not None and candidate.group == group
            for block in candidate.content["devices"]
        ]
        assert len(declared) == 35
        assert sorted(declared) == sorted(SHIPPED_TYPES)
        # One mapping per type across the shipped profiles of a set.
        assert len(set(declared)) == len(declared)

    def test_every_shipped_file_is_filed_under_one_set(self) -> None:
        """The directory alone says which SDK a file is for."""
        products, _ = scan_builtin(SOURCE_BUILTIN)

        for candidate in products:
            assert candidate.group in PROFILE_GROUPS, candidate.location
            assert candidate.location == (
                f"{BUILTIN_VENDOR}/{candidate.group}/{candidate.product}.yaml"
            )

    def test_a_products_two_files_carry_one_name(self) -> None:
        """One product to the user: no "Neo" in an id, a label or a model."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        named = {
            group: {p.id: (p.name, p.localized_name("zh-Hans")) for p in files}
            for group, files in itertools.groupby(
                sorted(products, key=lambda p: p.group), key=lambda p: p.group
            )
        }

        assert named[GROUP_NEO] == named[GROUP_CLASSIC]
        for candidate in products:
            assert "neo" not in candidate.id.lower()
            assert "neo" not in candidate.name.lower()
            assert "Neo" not in candidate.localized_name("zh-Hans")
        # Within a set, no two products read the same.
        names = [name for name, _ in named[GROUP_CLASSIC].values()]
        assert len(set(names)) == len(names)

    def test_the_two_sets_differ_only_where_the_sdks_do(self) -> None:
        """The light's mode range, the fan's speed range, and the ids Neo shortens."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        hashes: dict[str, dict[str, str]] = {}
        for candidate in products:
            hashes.setdefault(candidate.id, {})[candidate.group] = candidate.hash

        differ = {
            product_id
            for product_id, by_group in hashes.items()
            if by_group[GROUP_CLASSIC] != by_group[GROUP_NEO]
        }
        assert differ == {
            f"{BUILTIN_VENDOR}/{name}"
            for name in {"fan", "light", "lightbulb"} | NEO_RENAMED_PRODUCTS
        }

    def test_a_shortened_id_is_all_a_neo_file_changes(self) -> None:
        """With the classic names put back, a renamed Neo file is the classic one."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        content = {(p.product, p.group): p.content for p in products}
        classic_name = {neo: classic for classic, neo in NEO_PARAM_IDS.items()}
        assert len(classic_name) == len(NEO_PARAM_IDS)

        def renamed(node: Any) -> Any:
            if isinstance(node, dict):
                return {
                    key: classic_name.get(value, value)
                    if key == "param"
                    else renamed(value)
                    for key, value in node.items()
                }
            if isinstance(node, list):
                return [renamed(item) for item in node]
            return node

        for product in sorted(NEO_RENAMED_PRODUCTS):
            neo = content[product, GROUP_NEO]
            assert renamed(neo) != neo, product
            assert renamed(neo) == content[product, GROUP_CLASSIC], product

    def test_every_id_a_neo_file_names_is_one_neo_firmware_can_have(self) -> None:
        """Neo's SDK refuses an id over 15 bytes or with a dot in it.

        An entity that reads such a parameter would be created on no device.
        """
        products, _ = scan_builtin(SOURCE_BUILTIN)

        def params(blocks: Any) -> list[str]:
            return [
                attribute.param
                for block in blocks
                for entity in block.entities
                for attribute in (
                    *entity.attributes.values(),
                    *entity.extra_attributes.values(),
                )
            ]

        named = 0
        for candidate in products:
            if candidate.group != GROUP_NEO:
                continue
            assert candidate.content is not None
            devices, services = profile_blocks(candidate.content, candidate.location)
            for param in params([*devices, *services]):
                named += 1
                assert neo_id_problem(param) is None, (candidate.location, param)
        assert named > 100
        # The classic names that are over the limit are the ones renamed, and
        # one that is not: the fourth zone alarm is named like the other three.
        for classic, neo in NEO_PARAM_IDS.items():
            assert neo_id_problem(neo) is None, neo
            if classic != "CO Alarm State":
                assert neo_id_problem(classic) is not None, classic

    def test_every_shipped_product_has_the_whole_service_layer(self) -> None:
        """Services come from the layer, the same ten for every product."""
        registry = builtin_registry(_product_for("esp.device.switch"))

        assert registry.device_types == ["esp.device.switch"]
        assert len(registry.service_types) == 10

    def test_every_shipped_product_is_one_type_named_for_the_user(self) -> None:
        """A user whose device is one thing picks that one thing."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        filed = {(p.id, p.group): p for p in products}

        for device_type, group in itertools.product(
            SHIPPED_TYPES, sorted(PROFILE_GROUPS)
        ):
            candidate = filed[_product_for(device_type), group]
            assert candidate.content is not None
            assert [b["type"] for b in candidate.content["devices"]] == [device_type]
            # Named for the user, not by type: "Light", not "esp.device.light".
            assert "esp.device" not in candidate.label
            assert candidate.label.isascii()
            assert candidate.localized_label("zh-Hans") != candidate.label
            # Written per device type, not per hardware: for firmware that
            # reports "*" as its model.
            assert candidate.model == MODEL_GENERIC

    def test_the_shipped_products_are_told_apart_by_their_path(self) -> None:
        """The list key is source plus path, which is what a second copy differs in."""
        products, _ = scan_builtin(SOURCE_BUILTIN)

        assert sorted(p.key for p in products) == sorted(
            f"{SOURCE_BUILTIN}:{p.location}" for p in products
        )


class TestLocalScan:
    """Products a vendor drops in <config>/esp_weaver/."""

    def test_an_absent_directory_is_created_and_empty(self, tmp_path: Path) -> None:
        """Someone browsing their config folder should see where profiles go."""
        custom_dir = tmp_path / "esp_weaver"

        products, problems = scan_local(custom_dir, SOURCE_LOCAL)

        assert (products, problems) == ([], [])
        assert custom_dir.is_dir()

    def test_a_file_in_the_directory_is_a_product_of_its_own_vendor(
        self, tmp_path: Path
    ) -> None:
        """The file names its vendor and product; the file name says nothing."""
        (tmp_path / "mine.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        products, _ = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert products[0].source == SOURCE_LOCAL
        assert products[0].label == "acme/thing"
        assert products[0].location == "mine.yaml"

    def test_a_subdirectory_does_not_name_the_vendor(self, tmp_path: Path) -> None:
        """Files may be sorted into folders; the folder is not read as a vendor."""
        (tmp_path / "xiaomi").mkdir()
        (tmp_path / "xiaomi" / "bulb.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        products, _ = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert products[0].location == "xiaomi/bulb.yaml"

    def test_a_file_without_a_vendor_or_product_is_refused(
        self, tmp_path: Path
    ) -> None:
        """Nothing is inferred from the path; the file has to say what it is."""
        for key in ("vendor", "product"):
            doc = _minimal_profile("esp.device.aroma")
            del doc[key]
            (tmp_path / f"no_{key}.yaml").write_text(yaml.safe_dump(doc))

        products, problems = scan_local(tmp_path, SOURCE_LOCAL)

        assert products == []
        assert sorted((p.kind, p.filename) for p in problems) == [
            ("invalid", "no_product.yaml"),
            ("invalid", "no_vendor.yaml"),
        ]
        assert all(
            f"required key not provided at '{key}'" in problem.detail
            for key, problem in zip(
                ("product", "vendor"),
                sorted(problems, key=lambda p: p.filename),
                strict=True,
            )
        )

    def test_yml_is_read_too(self, tmp_path: Path) -> None:
        """The extension a vendor happens to type must not decide anything."""
        (tmp_path / "mine.yml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        products, _ = scan_local(tmp_path, SOURCE_LOCAL)
        assert [p.id for p in products] == ["acme/thing"]

    def test_other_files_in_the_directory_are_left_alone(self, tmp_path: Path) -> None:
        """A vendor's notes next to their profile are not fed to the parser."""
        (tmp_path / "notes.md").write_text("not a profile")
        (tmp_path / ".mine.yaml.123.tmp").write_text("half written")
        (tmp_path / "mine.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        products, problems = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert problems == []

    def test_a_broken_file_does_not_take_the_others_down(self, tmp_path: Path) -> None:
        """One bad file costs its own product, not the list."""
        (tmp_path / "a_broken.yaml").write_text(
            "version: 1\nvendor: acme\nproduct: thing\nmodel: T1\ndevices: [{nope: 1}]\n"
        )
        (tmp_path / "b_good.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        products, problems = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert [(p.kind, p.filename) for p in problems] == [
            ("invalid", "a_broken.yaml")
        ]
        assert "a_broken.yaml" in problems[0].detail

    def test_a_file_that_is_not_utf8_does_not_take_the_others_down(
        self, tmp_path: Path
    ) -> None:
        """A profile re-saved in a local codepage raises UnicodeDecodeError."""
        profile = _minimal_profile("esp.device.aroma")
        profile["devices"][0]["entities"][0]["name"] = "香薰机"
        (tmp_path / "a_gbk.yaml").write_bytes(
            yaml.safe_dump(profile, allow_unicode=True).encode("gbk")
        )
        (tmp_path / "b_good.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.diffuser"))
        )

        products, problems = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert [(p.kind, p.filename) for p in problems] == [("invalid", "a_gbk.yaml")]
        assert "UTF-8" in problems[0].detail

    def test_an_unforeseen_read_failure_is_contained(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Whatever the readers did not anticipate must not reach setup."""
        (tmp_path / "a_odd.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )
        (tmp_path / "b_good.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.diffuser"))
        )

        def explode(raw: str, name: str) -> Any:
            if name.endswith("a_odd.yaml"):
                raise MemoryError("out of nowhere")
            return parse_profile(raw, name)

        monkeypatch.setattr(library_loader, "parse_profile", explode)

        products, problems = scan_local(tmp_path, SOURCE_LOCAL)

        assert [p.id for p in products] == ["acme/thing"]
        assert [(p.kind, p.filename) for p in problems] == [("invalid", "a_odd.yaml")]

    def test_any_vendor_in_builtin_package_is_loaded_without_problems(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Third-party vendors shipped in ``esp-weaver-profiles`` load cleanly."""
        (tmp_path / "acme" / "classic").mkdir(parents=True)
        (tmp_path / "acme" / "classic" / "thing.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.custom"))
        )
        monkeypatch.setattr(loader_module, "PROFILE_DIR", tmp_path)

        products, problems = scan_builtin(SOURCE_BUILTIN)

        assert [p.id for p in products] == ["acme/thing"]
        assert problems == []


class TestImplementedFiltering:
    """Only platforms esp_weaver has an implementation for produce entities."""

    def test_every_shipped_device_type_produces_entities(self) -> None:
        """A declaration nothing can build is a silent no-op, so there are none."""
        registry = shipped_registry()
        for device_type in registry.device_types:
            declared = registry.get_device(device_type)
            assert declared is not None
            if not any(entity.mapped for entity in declared.entities):
                continue
            assert _implemented_entities(registry, device_type), device_type

    def test_unimplemented_entities_are_dropped(self) -> None:
        """A platform without an implementation yields nothing."""
        doc = _minimal_profile("esp.device.x")
        doc["devices"][0]["entities"][0]["platform"] = "camera"
        validated = validate_profile(doc, "camera.yaml")
        devices, services = profile_blocks(validated, "camera.yaml")
        registry = ProfileRegistry.for_product("camera", devices, services, [])

        assert _implemented_entities(registry, "esp.device.x") == []

    def test_implemented_entities_survive(self) -> None:
        """A sensor device type still yields entities."""
        registry = shipped_registry()
        entities = _implemented_entities(registry, "esp.device.sensor")
        assert entities
        assert all(e.platform in IMPLEMENTED_PLATFORMS for e in entities)

    def test_unknown_device_type_yields_nothing(self) -> None:
        """An unmapped type is not an error."""
        registry = shipped_registry()
        assert _implemented_entities(registry, "esp.device.nonexistent") == []

    def test_a_small_product_knows_only_its_own_types(self) -> None:
        """Picking the switch product does not bring the whole model along."""
        registry = builtin_registry("espressif/switch")

        assert registry.device_types == ["esp.device.switch"]
        assert len(registry.service_types) == 10


class TestShippedEntityCategories:
    """Where the shipped profiles put their entities in the UI.

    The category comes from the YAML rather than from the platform code, so it
    is the declarations that have to be checked.
    """

    def _shipped(self, platform: str) -> list[EntitySpec]:
        """Return every implemented entity the built-ins declare for one platform."""
        registry = shipped_registry()
        return [
            entity
            for device_type in registry.device_types
            for entity in _implemented_entities(registry, device_type)
            if entity.platform == platform
        ]

    def test_number_entities_are_config_entities(self) -> None:
        """Thresholds and intervals are settings, not dashboard controls."""
        numbers = self._shipped("number")

        assert numbers
        assert [
            entity.key
            for entity in numbers
            if entity.entity_category != EntityCategory.CONFIG.value
        ] == []

    def test_sensor_entities_are_not_categorised(self) -> None:
        """A reading is what the device is for, so it belongs on the dashboard."""
        sensors = self._shipped("sensor")

        assert sensors
        assert [
            entity.key for entity in sensors if entity.entity_category is not None
        ] == []


class TestCatalogAndRepairs:
    """The catalog offers what can be found, and says what could not be read."""

    @pytest.fixture(autouse=True)
    def _config_dir(self, own_config_dir: Path) -> None:
        """Write profiles somewhere this test owns, not the shared config."""

    @staticmethod
    def _write(hass: HomeAssistant, body: str, name: str = "mine.yaml") -> Path:
        """Put a vendor profile in the configuration directory."""
        custom_dir = Path(hass.config.path(CUSTOM_PROFILE_DIR))
        custom_dir.mkdir(exist_ok=True)
        path = custom_dir / name
        path.write_text(body)
        return path

    async def test_the_config_directory_is_where_vendor_profiles_are_read(
        self, hass: HomeAssistant
    ) -> None:
        """<config>/esp_weaver/ is the documented path, so pin it here."""
        await hass.async_add_executor_job(
            self._write, hass, yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )

        catalog = await async_get_catalog(hass)

        [mine] = catalog.by_id("acme/thing")
        assert mine.source == SOURCE_LOCAL
        assert mine.key == f"{SOURCE_LOCAL}:mine.yaml"
        assert catalog.by_id(_product_for("esp.device.switch"))

    async def test_the_catalog_is_cached_until_refreshed(
        self, hass: HomeAssistant
    ) -> None:
        """Repeated lookups reuse the same object; a refresh reads again."""
        first = await async_get_catalog(hass)
        second = await async_get_catalog(hass)
        third = await async_refresh_catalog(hass)

        assert first is second
        assert first is not third
        assert set(first.candidates) == set(third.candidates)

    async def test_a_local_copy_of_a_shipped_product_is_listed_beside_it(
        self, hass: HomeAssistant
    ) -> None:
        """Nothing is hidden: both copies are offered, and the user picks."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        switch = next(p for p in products if p.id == "espressif/switch")
        assert switch.content is not None
        edited = {**switch.content, "product_label": "My switch"}
        await hass.async_add_executor_job(
            self._write, hass, yaml.safe_dump(edited), "switch.yaml"
        )

        catalog = await async_get_catalog(hass)

        copies = catalog.by_id("espressif/switch")
        assert [(c.source, c.label, c.group) for c in copies] == [
            (SOURCE_LOCAL, "My switch", ""),
            (SOURCE_BUILTIN, switch.label, GROUP_CLASSIC),
            (SOURCE_BUILTIN, switch.label, GROUP_NEO),
        ]

    async def test_an_unusable_profile_raises_a_repair(
        self, hass: HomeAssistant
    ) -> None:
        """Editing over Samba means the log is not somewhere they will look."""
        await hass.async_add_executor_job(
            self._write,
            hass,
            "version: 1\nvendor: acme\nproduct: thing\nmodel: T1\ndevices: [{nope: 1}]\n",
        )

        await async_get_catalog(hass)

        issue = ir.async_get(hass).async_get_issue(
            DOMAIN, "profile_file_invalid_esp_weaver_mine.yaml"
        )
        assert issue is not None
        assert issue.severity == ir.IssueSeverity.WARNING
        assert issue.translation_placeholders is not None
        assert issue.translation_placeholders["filename"] == "mine.yaml"

    async def test_fixing_the_file_clears_the_repair(self, hass: HomeAssistant) -> None:
        """A repair that outlives its cause is worse than none."""
        await hass.async_add_executor_job(
            self._write,
            hass,
            "version: 1\nvendor: acme\nproduct: thing\nmodel: T1\ndevices: [{nope: 1}]\n",
        )
        await async_get_catalog(hass)

        await hass.async_add_executor_job(
            self._write, hass, yaml.safe_dump(_minimal_profile("esp.device.aroma"))
        )
        await async_refresh_catalog(hass)

        assert (
            ir.async_get(hass).async_get_issue(
                DOMAIN, "profile_file_invalid_esp_weaver_mine.yaml"
            )
            is None
        )

    async def test_other_vendors_in_builtin_package_raise_no_repair(
        self,
        real_builtin_profiles: None,
        hass: HomeAssistant,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Third-party vendors shipped in ``esp-weaver-profiles`` raise no repair."""
        (tmp_path / "acme" / "classic").mkdir(parents=True)
        (tmp_path / "acme" / "classic" / "thing.yaml").write_text(
            yaml.safe_dump(_minimal_profile("esp.device.custom"))
        )
        monkeypatch.setattr(loader_module, "PROFILE_DIR", tmp_path)

        catalog = await async_get_catalog(hass)

        assert catalog.by_id("acme/thing")
        assert [
            issue_id
            for domain, issue_id in ir.async_get(hass).issues
            if domain == DOMAIN
        ] == []

    async def test_a_clean_load_raises_nothing(self, hass: HomeAssistant) -> None:
        """The shipped profiles on their own are not a problem."""
        await async_get_catalog(hass)

        assert [
            issue_id
            for domain, issue_id in ir.async_get(hass).issues
            if domain == DOMAIN
        ] == []

    def test_a_candidate_describes_itself_without_its_content(self) -> None:
        """Diagnostics lists the products; it does not dump every mapping."""
        candidate = ProductCandidate.from_parsed(
            parse_profile_document(
                {
                    **_minimal_profile("esp.device.x"),
                    "product_label": "X",
                    "product": "x",
                },
                "x.yaml",
            ),
            source=SOURCE_LOCAL,
        )

        described = candidate.describe()
        assert described["id"] == "acme/x"
        assert "content" not in described
        assert described["hash"] == candidate.hash
