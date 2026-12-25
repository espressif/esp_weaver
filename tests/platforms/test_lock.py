# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for the profile-driven lock platform."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

from aioespweaver.managers.property_manager import WriteOutcome
from aioespweaver.profiles.binding import EntityBinding, ParamBinding
from aioespweaver.profiles.schema import AttributeSpec
import pytest

from custom_components.esp_weaver.lock import ESPWeaverLock
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from tests.conftest import TEST_DEVICE_NAME, TEST_NODE_ID, record_state_writes

DEVICE = "Lock"
PARAM = "Lock State"
UNLOCKED = 0
LOCKED = 1
JAMMED = 2


def _binding(**overrides: Any) -> EntityBinding:
    """Build a lock binding whose numbers the profile names."""
    spec = AttributeSpec(
        name="state",
        param=PARAM,
        data_type="int",
        properties=("read", "write"),
        bounds={"min": 0, "max": 2, "step": 1},
        value_map={UNLOCKED: "unlocked", LOCKED: "locked", JAMMED: "jammed"},
    )
    defaults: dict[str, Any] = {
        "node_id": TEST_NODE_ID,
        "device_name": DEVICE,
        "device_type": "esp.device.lock",
        "platform": "lock",
        "name": "Lock",
        "key": "lock",
        "attributes": {
            "state": ParamBinding(device_name=DEVICE, attribute="state", spec=spec)
        },
    }
    return EntityBinding(**{**defaults, **overrides})


def _entity(coordinator: MagicMock, report: dict[str, Any] | None = None) -> Any:
    return ESPWeaverLock(coordinator, _binding(), TEST_DEVICE_NAME, report=report)


class TestLockReads:
    """Turning the reported number into a lock state."""

    def test_starts_unknown(self, coordinator: MagicMock) -> None:
        """Nothing is assumed before the device has reported, jammed included."""
        entity = _entity(coordinator)

        assert entity.is_locked is None
        assert entity.is_jammed is None

    def test_reads_locked(self, coordinator: MagicMock) -> None:
        """The value the profile calls locked is locked."""
        entity = _entity(coordinator, {PARAM: LOCKED})

        assert entity.is_locked is True
        assert entity.is_jammed is False

    def test_reads_unlocked(self, coordinator: MagicMock) -> None:
        """The value the profile calls unlocked is not locked."""
        entity = _entity(coordinator, {PARAM: UNLOCKED})

        assert entity.is_locked is False

    def test_reads_jammed(self, coordinator: MagicMock) -> None:
        """A jam is neither locked nor a silent failure."""
        entity = _entity(coordinator, {PARAM: JAMMED})

        assert entity.is_jammed is True
        assert entity.is_locked is False


class TestLockWrites:
    """Locking and unlocking."""

    async def test_lock_writes_the_mapped_number(
        self, hass: HomeAssistant, coordinator: MagicMock
    ) -> None:
        """Home Assistant's lock becomes the number the device expects."""
        entity = _entity(coordinator)
        entity.hass = hass
        entity.entity_id = "lock.test"

        await entity.async_lock()

        coordinator.api.set_params.assert_awaited_once_with(
            TEST_NODE_ID, {DEVICE: {PARAM: LOCKED}}
        )
        assert entity.is_locked is True

    async def test_unlock_writes_the_mapped_number(
        self, hass: HomeAssistant, coordinator: MagicMock
    ) -> None:
        """Unlocking is the inverse trip through the same map."""
        entity = _entity(coordinator, {PARAM: LOCKED})
        entity.hass = hass
        entity.entity_id = "lock.test"

        await entity.async_unlock()

        coordinator.api.set_params.assert_awaited_once_with(
            TEST_NODE_ID, {DEVICE: {PARAM: UNLOCKED}}
        )
        assert entity.is_locked is False

    async def test_failed_unlock_does_not_show_unlocked(
        self, hass: HomeAssistant, coordinator: MagicMock
    ) -> None:
        """An unconfirmed unlock must not leave the lock showing unlocked."""
        entity = _entity(coordinator, {PARAM: LOCKED})
        entity.hass = hass
        entity.entity_id = "lock.test"
        writes = record_state_writes(entity)
        coordinator.api.set_params = AsyncMock(return_value=WriteOutcome.UNREACHABLE)

        with pytest.raises(HomeAssistantError):
            await entity.async_unlock()

        assert entity.is_locked is True
        writes.assert_not_called()
