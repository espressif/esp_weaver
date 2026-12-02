# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test putting a RainMaker Neo node config into the classic shape."""

import copy
from typing import Any

from custom_components.esp_weaver.iot.parsers.neo_node import classic_node_config
from tests.iot.neo_fake import NEO_LIGHT


def _param(config: dict[str, Any], device: str, param: str) -> dict[str, Any]:
    """Return one param of one device or service, found by its classic name."""
    for entry in [*config.get("devices", []), *config.get("services", [])]:
        if entry["name"] == device:
            return next(p for p in entry["params"] if p["name"] == param)
    raise AssertionError(f"no {device}")


class TestClassicNodeConfig:
    """What a Neo node says, in the words everything above the client reads."""

    def test_the_wrapper_comes_off(self) -> None:
        """``info``, ``devices`` and ``services`` are found where classic has them."""
        config = classic_node_config(NEO_LIGHT)

        assert config["info"]["model"] == "light"
        assert config["info"]["fw_version"] == "1.0"
        assert [d["type"] for d in config["devices"]] == ["esp.device.lightbulb"]
        assert [s["type"] for s in config["services"]] == ["esp.service.system"]
        assert "config" not in config

    def test_an_id_is_the_name(self) -> None:
        """Devices, services and params are looked up by name; Neo says id."""
        config = classic_node_config(NEO_LIGHT)

        assert [d["name"] for d in config["devices"]] == ["Light"]
        assert [s["name"] for s in config["services"]] == ["System"]
        assert [p["name"] for p in config["devices"][0]["params"]] == [
            "Name",
            "Power",
            "Light Mode",
            "Effect",
        ]
        assert _param(config, "System", "Reboot")["type"] == "esp.param.reboot"

    def test_what_a_param_says_about_itself_is_kept(self) -> None:
        """Type, data type, access, bounds and widget are the same words in both."""
        power = _param(classic_node_config(NEO_LIGHT), "Light", "Power")

        assert power["type"] == "esp.param.power"
        assert power["data_type"] == "bool"
        assert power["properties"] == ["read", "write"]
        assert power["ui_type"] == "esp.ui.toggle"
        # Nothing the node said is dropped.
        assert power["id"] == "Power"

    def test_the_strings_a_param_allows_are_valid_strs(self) -> None:
        """Classic lists the strings; Neo pairs each value with a label."""
        effect = _param(classic_node_config(NEO_LIGHT), "Light", "Effect")

        assert effect["valid_strs"] == ["none", "rainbow"]
        assert effect["valid_values"][1] == {"value": "rainbow", "label": "Rainbow"}

    def test_what_a_number_means_is_not_made_into_strings(self) -> None:
        """Classic has no word for it, so the labels stay where Neo put them."""
        mode = _param(classic_node_config(NEO_LIGHT), "Light", "Light Mode")

        assert "valid_strs" not in mode
        assert mode["bounds"] == {"min": 1, "max": 2, "step": 1}
        assert mode["valid_values"][0] == {"value": 1, "label": "HSV"}

    def test_the_document_handed_in_is_left_alone(self) -> None:
        """The caller's copy is what the device said, and stays that."""
        original = copy.deepcopy(NEO_LIGHT)

        classic_node_config(NEO_LIGHT)

        assert original == NEO_LIGHT

    def test_a_bare_document_is_taken_as_it_is(self) -> None:
        """Firmware that drops the wrapper is still read."""
        config = classic_node_config(NEO_LIGHT["config"])

        assert config["info"]["name"] == "Light"
        assert config["devices"][0]["name"] == "Light"

    def test_a_name_the_node_gave_is_not_replaced(self) -> None:
        """Should Neo ever send both, the name is the name."""
        config = classic_node_config(
            {"config": {"devices": [{"id": "light-1", "name": "Desk", "params": []}]}}
        )

        assert config["devices"][0]["name"] == "Desk"

    def test_what_is_not_an_entry_is_passed_through(self) -> None:
        """A malformed list is the resolver's to refuse, not this module's."""
        config = classic_node_config(
            {
                "config": {
                    "devices": ["oops", {"id": "Fan", "params": ["oops", {"id": 3}]}],
                    "services": "none",
                }
            }
        )

        assert config["devices"][0] == "oops"
        assert config["devices"][1]["name"] == "Fan"
        assert config["devices"][1]["params"] == ["oops", {"id": 3}]
        assert config["services"] == "none"

    def test_values_that_are_not_strings_give_no_valid_strs(self) -> None:
        """A string param whose list holds nothing usable gets no list at all."""
        config = classic_node_config(
            {
                "config": {
                    "devices": [
                        {
                            "id": "Fan",
                            "params": [
                                {
                                    "id": "Mode",
                                    "data_type": "string",
                                    "valid_values": [{"value": 1}, "auto"],
                                }
                            ],
                        }
                    ]
                }
            }
        )

        assert "valid_strs" not in config["devices"][0]["params"][0]
