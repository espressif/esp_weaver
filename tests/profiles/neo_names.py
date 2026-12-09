# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The parameters a shipped Neo profile names otherwise than the classic one.

ESP RainMaker Neo limits a parameter id to 15 bytes; the classic SDK has no
limit, and some names of the classic reference firmware are longer. A
``neo/`` file names those parameters by a shorter id and is otherwise the
``classic/`` file: the same types, entities and keys. ``CO Alarm State`` fits
the limit and is shortened with the three zone alarms beside it, which do not.
"""

from typing import Final

# Classic name -> the id the Neo file uses for the same parameter.
NEO_PARAM_IDS: Final[dict[str, str]] = {
    "Setpoint Temperature": "Setpoint Temp",
    "Fire Alarm State": "Fire Alarm",
    "Water Alarm State": "Water Alarm",
    "CO Alarm State": "CO Alarm",
    "Burglary Alarm State": "Burglary Alarm",
    "Gesture Confidence": "Confidence",
    "Orientation Change": "Orient Change",
    "Clap Single Event": "Single Clap",
    "Clap Double Event": "Double Clap",
    "Clap Triple Event": "Triple Clap",
    "Wake Window Status": "Wake Window",
    "Ambient Temperature": "Ambient Temp",
    "Ambient Humidity": "Ambient Humid",
    "threshold_alarm_enabled": "alarm_enabled",
    "Channel Relative": "Channel Step",
    "Add_zigbee_device": "Add_zigbee_dev",
    **{
        f"{reading}_{end}_threshold": f"{reading}_{end}"
        for reading in (
            "temp",
            "humidity",
            "illuminance",
            "pressure",
            "co2",
            "voc",
            "pm25",
        )
        for end in ("min", "max")
    },
}

# The shipped products with at least one such parameter.
NEO_RENAMED_PRODUCTS: Final[frozenset[str]] = frozenset(
    {
        "air_conditioner",
        "alarm_panel",
        "humidity_sensor",
        "imu_gesture",
        "low_power_sleep",
        "sensor",
        "thermostat",
        "tv",
        "water_heater_control",
        "zigbee_gateway",
    }
)


def neo_param_id(classic_name: str) -> str:
    """Return the id a Neo file names a classic parameter by."""
    return NEO_PARAM_IDS.get(classic_name, classic_name)
