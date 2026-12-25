# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Integration-wide constants and tuning knobs.

A name only one module uses lives in that module. The device layer's constants
(KEY_*, RAINMAKER_*) come from ``aioespweaver.specs``.
"""

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "esp_weaver"

# The one event the integration fires: a sensor alert beginning or ending.
# docs/device_profiles_in_detail.md lists the fields.
EVENT_ALERT: Final = f"{DOMAIN}_alert"
# `kind` in the event data: a level the profile declares on an attribute, or
# a reading past a threshold number the user set.
ALERT_KIND_LEVEL: Final = "level"
ALERT_KIND_THRESHOLD: Final = "threshold"
# `end` in a threshold event: which end of the user's range a reading went
# past. Also names the translation string the message is worded from.
THRESHOLD_ALERT_HIGH: Final = "high"
THRESHOLD_ALERT_LOW: Final = "low"

PLATFORMS: Final[tuple[Platform, ...]] = (
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.DATE,
    Platform.DATETIME,
    Platform.EVENT,
    Platform.FAN,
    Platform.HUMIDIFIER,
    Platform.LAWN_MOWER,
    Platform.LIGHT,
    Platform.LOCK,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SIREN,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.TIME,
    Platform.VACUUM,
    Platform.VALVE,
    Platform.WATER_HEATER,
)

# Config entry keys
CONF_NODE_ID: Final = "node_id"
CONF_CUSTOM_POP: Final = "custom_pop"
CONF_SECURITY_VERSION: Final = "security_version"
# Whether the device's mDNS record said what it is; False for older firmware,
# whose model is then not held against the product (aioespweaver.profiles.fit).
CONF_IDENTITY_ADVERTISED: Final = "identity_advertised"
# The local control protocol of the device, "classic" or "neo". Written only
# for Neo; an entry without it is classic.
CONF_PROTOCOL: Final = "protocol"
