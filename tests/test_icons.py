# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for the icons the integration ships."""

from custom_components.esp_weaver.const import DOMAIN
from homeassistant.const import SERVICE_RELOAD
from homeassistant.core import HomeAssistant
from homeassistant.helpers.icon import async_get_icons


async def test_the_reload_action_has_an_icon(hass: HomeAssistant) -> None:
    """Home Assistant finds an icon for the one action the integration offers."""
    icons = await async_get_icons(hass, "services", {DOMAIN})

    assert icons[DOMAIN][SERVICE_RELOAD]["service"].startswith("mdi:")
