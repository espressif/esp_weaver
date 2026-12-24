# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The shipped products, resolved against nodes as firmware reports them."""

from typing import Any

from aioespweaver.profiles.resolver import resolve_bindings

from tests.conftest import shipped_registry


def _param(name: str, **kwargs: Any) -> dict[str, Any]:
    """Build a node-reported parameter definition."""
    return {"name": name, **kwargs}


def _node_config(*devices: dict[str, Any]) -> dict[str, Any]:
    """Wrap devices in a node config document."""
    return {"node_id": "node1", "devices": list(devices)}


class TestShippedProfilesResolve:
    """The real profiles bind against a realistic node config."""

    def test_binary_sensor_device_resolves(self) -> None:
        """esp.device.binary-sensor yields its implemented entities."""
        registry = shipped_registry()
        config = _node_config(
            {
                "name": "Binary Sensor",
                "type": "esp.device.binary-sensor",
                "params": [
                    _param("State", data_type="bool", properties=["read"]),
                    _param(
                        "device_class", data_type="string", properties=["read", "write"]
                    ),
                    _param(
                        "debounce_time",
                        data_type="int",
                        properties=["read", "write"],
                        bounds={"min": 10, "max": 1000, "step": 10},
                    ),
                    _param(
                        "report_interval",
                        data_type="int",
                        properties=["read", "write"],
                        bounds={"min": 100, "max": 10000, "step": 100},
                    ),
                ],
            }
        )
        params = {"Binary Sensor": {"State": False, "device_class": "motion"}}

        bindings = resolve_bindings("node1", config, params, registry)
        platforms = {b.platform for b in bindings}

        assert "binary_sensor" in platforms
        sensor = next(b for b in bindings if b.platform == "binary_sensor")
        assert sensor.device_class == "motion"

    def test_speaker_transport_commands_use_the_firmware_spelling(self) -> None:
        """A map is always firmware value -> HA value, transport commands included."""
        registry = shipped_registry()
        config = _node_config(
            {
                "name": "Speaker",
                "type": "esp.device.speaker",
                "params": [
                    _param("Power", data_type="bool", properties=["read", "write"]),
                    _param(
                        "Media Control",
                        data_type="string",
                        properties=["read", "write"],
                        valid_strs=["Play", "Pause", "Stop", "Next", "Previous"],
                    ),
                ],
            }
        )

        binding = resolve_bindings("node1", config, {}, registry)[0]
        control = binding.attributes["media_control"]

        assert control.ha_options == ("play", "pause", "stop", "next", "previous")
        assert control.to_device("play") == "Play"

    def test_device_with_no_matching_params_yields_nothing(self) -> None:
        """A node reporting unrelated parameters produces no entities."""
        registry = shipped_registry()
        config = _node_config(
            {
                "name": "Sensor",
                "type": "esp.device.sensor",
                "params": [_param("Totally Unrelated", data_type="int")],
            }
        )

        assert resolve_bindings("node1", config, {}, registry) == []

    def test_malformed_device_entry_is_skipped(self) -> None:
        """A non-dict entry in devices does not crash resolution."""
        registry = shipped_registry()
        config: dict[str, Any] = {"devices": ["not-a-device", None]}

        assert resolve_bindings("node1", config, {}, registry) == []

    def test_empty_config_is_safe(self) -> None:
        """A config with no devices resolves to nothing."""
        registry = shipped_registry()
        assert resolve_bindings("node1", {}, None, registry) == []
