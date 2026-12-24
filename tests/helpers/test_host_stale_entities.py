# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Entities a node no longer describes are removed from the registry."""

import json
from typing import Any
from unittest.mock import MagicMock

from aioespweaver.managers.entity_discovery import (
    BindingResolver,
    DeviceDiscoveryManager,
)
from aioespweaver.profiles.binding import EntityBinding
from aioespweaver.profiles.registry import ProfileRegistry
from aioespweaver.profiles.resolver import resolve_bindings
from aioespweaver.profiles.schema import DeviceProfile
from pytest_homeassistant.common import MockConfigEntry

from custom_components.esp_weaver.helpers.host import HomeAssistantHost
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er


def _resolver(registry: ProfileRegistry) -> BindingResolver:
    """Return the resolver the integration injects, backed by one registry."""

    async def resolve(
        node_id: str,
        raw_config: dict[str, Any],
        raw_params: dict[str, Any],
    ) -> list[EntityBinding]:
        return resolve_bindings(node_id, raw_config, raw_params, registry)

    return resolve


class SwitchNode:
    """A node with one switch, and the profile that maps it."""

    @staticmethod
    def _registry() -> ProfileRegistry:
        """Build a registry with one switchable device type."""
        registry = ProfileRegistry()
        registry.add_profiles(
            source="test.yaml",
            devices=[
                DeviceProfile.from_dict(
                    {
                        "type": "esp.device.switch",
                        "entities": [
                            {
                                "platform": "switch",
                                "name": "Switch",
                                "key": "power",
                                "attributes": {
                                    "state": {
                                        "param": "Power",
                                        "data_type": "bool",
                                        "properties": ["read", "write"],
                                    }
                                },
                            }
                        ],
                    },
                    "test.yaml",
                )
            ],
            services=[],
        )
        return registry

    @staticmethod
    def _properties() -> list[dict]:
        """Return a node report for one switch device."""
        config_data = {
            "node_id": "node123",
            "info": {"name": "Test Device"},
            "devices": [
                {
                    "name": "Switch",
                    "type": "esp.device.switch",
                    "params": [{"name": "Power"}],
                }
            ],
        }
        return [
            {"name": "config", "value": json.dumps(config_data).encode()},
            {
                "name": "params",
                "value": json.dumps({"Switch": {"Power": True}}).encode(),
            },
        ]


class TestStaleEntityRemoval:
    """Reflashing a board with a different set of devices."""

    @staticmethod
    def _manager(
        hass: HomeAssistant,
        profiles: ProfileRegistry | None = None,
    ) -> DeviceDiscoveryManager:
        """Build a manager for the node the tests' config entry is for."""
        registry = MagicMock()
        registry.get_device.return_value = MagicMock()
        return DeviceDiscoveryManager(
            HomeAssistantHost(hass),
            registry,
            _resolver(profiles or SwitchNode._registry()),
        )

    @staticmethod
    def _register(entities: er.EntityRegistry, entry: MockConfigEntry, key: str) -> str:
        """Put one entity in the registry the way discovery would have."""
        return entities.async_get_or_create(
            "switch",
            "esp_weaver",
            f"node123_{key}",
            config_entry=entry,
        ).entity_id

    async def test_an_entity_the_firmware_dropped_is_removed(
        self, hass: HomeAssistant
    ) -> None:
        """Nothing else removes a stale entity: it reads as available."""
        entry = MockConfigEntry(domain="esp_weaver", unique_id="node123")
        entry.add_to_hass(hass)
        entities = er.async_get(hass)
        gone = self._register(entities, entry, "old_thermostat")
        kept = self._register(entities, entry, "power")

        await self._manager(hass).parse_and_discover_entities(
            "node123", SwitchNode._properties()
        )

        assert entities.async_get(gone) is None
        assert entities.async_get(kept) is not None

    async def test_a_node_that_resolved_nothing_removes_nothing(
        self, hass: HomeAssistant
    ) -> None:
        """A resolution producing nothing is far more often a bad answer.

        Removing every entity on the strength of one would be a poor trade.
        """
        entry = MockConfigEntry(domain="esp_weaver", unique_id="node123")
        entry.add_to_hass(hass)
        entities = er.async_get(hass)
        existing = self._register(entities, entry, "power")

        manager = self._manager(hass, ProfileRegistry())
        await manager.parse_and_discover_entities("node123", SwitchNode._properties())

        assert entities.async_get(existing) is not None

    async def test_an_entity_moved_to_another_platform_leaves_nothing_behind(
        self, hass: HomeAssistant
    ) -> None:
        """Editing a profile's platform keeps the key, so the key is not enough.

        Matching on it alone left the old switch in place beside the new light,
        both claiming to be the same thing.
        """
        entry = MockConfigEntry(domain="esp_weaver", unique_id="node123")
        entry.add_to_hass(hass)
        entities = er.async_get(hass)
        # Registered as a switch, which is what the profile used to say.
        was_a_switch = self._register(entities, entry, "power")

        registry = ProfileRegistry()
        registry.add_profiles(
            source="test.yaml",
            devices=[
                DeviceProfile.from_dict(
                    {
                        "type": "esp.device.switch",
                        "entities": [
                            {
                                "platform": "light",
                                "name": "Switch",
                                "key": "power",
                                "attributes": {
                                    "state": {
                                        "param": "Power",
                                        "data_type": "bool",
                                        "properties": ["read", "write"],
                                    }
                                },
                            }
                        ],
                    },
                    "test.yaml",
                )
            ],
            services=[],
        )

        manager = self._manager(hass, registry)
        await manager.parse_and_discover_entities("node123", SwitchNode._properties())

        assert entities.async_get(was_a_switch) is None

    async def test_another_node_sharing_the_entry_is_left_alone(
        self, hass: HomeAssistant
    ) -> None:
        """Only this node's own entities are this node's to forget."""
        entry = MockConfigEntry(domain="esp_weaver", unique_id="node123")
        entry.add_to_hass(hass)
        entities = er.async_get(hass)
        other = entities.async_get_or_create(
            "switch",
            "esp_weaver",
            "othernode_power",
            config_entry=entry,
        ).entity_id

        await self._manager(hass).parse_and_discover_entities(
            "node123", SwitchNode._properties()
        )

        assert entities.async_get(other) is not None
