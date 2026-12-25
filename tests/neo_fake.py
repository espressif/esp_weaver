# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""What a RainMaker Neo node answers: the switch example of its firmware."""

from typing import Any

# The switch example of the firmware repository (examples/switch), as its node
# config comes out: a name and the power, the power primary.
NEO_SWITCH: dict[str, Any] = {
    "node_id": "neo-node-2",
    "config": {
        "data_model": "default",
        "info": {
            "name": "Switch",
            "fw_version": "1.0",
            "type": "Switch",
            "model": "switch",
        },
        "devices": [
            {
                "id": "Switch",
                "type": "esp.device.switch",
                "primary": "Power",
                "params": [
                    {
                        "id": "Name",
                        "type": "esp.param.name",
                        "data_type": "string",
                        "properties": ["read", "write", "persist"],
                    },
                    {
                        "id": "Power",
                        "type": "esp.param.power",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                        "ui_type": "esp.ui.toggle",
                    },
                ],
            }
        ],
        "services": [
            {
                "id": "System",
                "type": "esp.service.system",
                "params": [
                    {
                        "id": "Reboot",
                        "type": "esp.param.reboot",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                    {
                        "id": "Network-Reset",
                        "type": "esp.param.network-reset",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                    {
                        "id": "Factory-Reset",
                        "type": "esp.param.factory-reset",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                ],
            }
        ],
    },
}
NEO_SWITCH_PARAMS: dict[str, Any] = {
    "Switch": {"Name": "Switch", "Power": False},
    "System": {"Reboot": False, "Network-Reset": False, "Factory-Reset": False},
}
