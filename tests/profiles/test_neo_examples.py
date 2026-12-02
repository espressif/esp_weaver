# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test what the shipped profiles build from RainMaker Neo's example firmware.

The configs and params are what the POSIX builds of the Neo repository's
``examples/light`` and ``examples/multi_device`` answered (at 50ba45b,
security 2); the switch is written out from the same parameter definitions.
They are resolved against the products filed under ``neo/``.
"""

import copy
from typing import Any

import pytest

from custom_components.esp_weaver.iot.parsers.neo_node import classic_node_config
from custom_components.esp_weaver.profiles.product import GROUP_CLASSIC, GROUP_NEO
from custom_components.esp_weaver.profiles.resolver import Resolution, resolve_bindings
from tests.conftest import shipped_registry
from tests.iot.neo_fake import NEO_SWITCH, NEO_SWITCH_PARAMS


def _param(
    param_id: str,
    param_type: str,
    data_type: str,
    properties: tuple[str, ...] = ("read", "write"),
    *,
    unit: str | None = None,
    bounds: tuple[int, int, int] | None = None,
    ui_type: str | None = None,
) -> dict[str, Any]:
    """Return one param as a Neo node config lists it, keys in its order."""
    param: dict[str, Any] = {
        "id": param_id,
        "type": param_type,
        "data_type": data_type,
        "properties": list(properties),
    }
    if unit:
        param["unit"] = unit
    if bounds:
        param["bounds"] = dict(zip(("min", "max", "step"), bounds, strict=True))
    if ui_type:
        param["ui_type"] = ui_type
    return param


NEO_LIGHT_EXAMPLE: dict[str, Any] = {
    "node_id": "neoexample01",
    "config": {
        "data_model": "default",
        "info": {
            "name": "Light",
            "fw_version": "1.0.0",
            "type": "light",
            "model": "light",
        },
        "devices": [
            {
                "id": "Light",
                "type": "esp.device.lightbulb",
                "primary": "Power",
                "params": [
                    _param(
                        "Name",
                        "esp.param.name",
                        "string",
                        ("read", "write", "persist"),
                    ),
                    _param("Power", "esp.param.power", "bool", ui_type="esp.ui.toggle"),
                    _param(
                        "Brightness",
                        "esp.param.brightness",
                        "int",
                        unit="percent",
                        bounds=(0, 100, 1),
                        ui_type="esp.ui.slider",
                    ),
                    _param(
                        "Hue",
                        "esp.param.hue",
                        "int",
                        unit="degrees",
                        bounds=(0, 360, 1),
                        ui_type="esp.ui.hue-slider",
                    ),
                    _param(
                        "Saturation",
                        "esp.param.saturation",
                        "int",
                        unit="percent",
                        bounds=(0, 100, 1),
                        ui_type="esp.ui.slider",
                    ),
                    _param(
                        "CCT",
                        "esp.param.cct",
                        "int",
                        unit="kelvin",
                        bounds=(2700, 6500, 100),
                        ui_type="esp.ui.slider",
                    ),
                    # A dropdown over the two modes the firmware defines:
                    # 1 = HSV, 2 = CCT. There is no 0.
                    _param(
                        "Light Mode",
                        "esp.param.light-mode",
                        "int",
                        bounds=(1, 2, 1),
                        ui_type="esp.ui.dropdown",
                    ),
                ],
            }
        ],
        "services": [
            {
                "id": "Local Control",
                "type": "esp.service.local_control",
                "params": [
                    _param("Type", "esp.param.local_control_type", "int", ("read",)),
                    _param("POP", "esp.param.local_control_pop", "string", ("read",)),
                    _param(
                        "Username",
                        "esp.param.local_control_username",
                        "string",
                        ("read",),
                    ),
                ],
            },
            {
                "id": "Time",
                "type": "esp.service.time",
                "params": [
                    _param("TZ", "esp.param.tz", "string"),
                    _param("TZ-POSIX", "esp.param.tz_posix", "string"),
                ],
            },
            {
                "id": "System",
                "type": "esp.service.system",
                "params": [
                    _param("Reboot", "esp.param.reboot", "bool"),
                    _param("Network-Reset", "esp.param.network-reset", "bool"),
                    _param("Factory-Reset", "esp.param.factory-reset", "bool"),
                ],
            },
        ],
    },
}
NEO_LIGHT_EXAMPLE_PARAMS: dict[str, Any] = {
    "Light": {
        "Name": "Light",
        "Power": True,
        "Brightness": 50,
        "Hue": 120,
        "Saturation": 100,
        "CCT": 0,
        "Light Mode": 1,
    },
    "Local Control": {"Type": 2, "POP": "abcd1234", "Username": "wifiprov"},
    "Time": {"TZ": "Asia/Shanghai", "TZ-POSIX": "CST-8"},
    "System": {"Reboot": False, "Network-Reset": False, "Factory-Reset": False},
}


def _name() -> dict[str, Any]:
    """Return the name param every device of the examples starts with."""
    return _param("Name", "esp.param.name", "string", ("read", "write", "persist"))


def _power() -> dict[str, Any]:
    """Return the standard power param."""
    return _param("Power", "esp.param.power", "bool", ui_type="esp.ui.toggle")


NEO_MULTI_DEVICE_EXAMPLE: dict[str, Any] = {
    "node_id": "neoexample01",
    "config": {
        "data_model": "default",
        "info": {
            "name": "Multi Device",
            "fw_version": "1.0.0",
            "type": "multi_device",
            "model": "multi_device",
        },
        "devices": [
            {
                "id": "Light",
                "type": "esp.device.lightbulb",
                "primary": "Power",
                "params": [
                    _name(),
                    _power(),
                    _param(
                        "Brightness",
                        "esp.param.brightness",
                        "int",
                        unit="percent",
                        bounds=(0, 100, 1),
                        ui_type="esp.ui.slider",
                    ),
                ],
            },
            {
                "id": "Fan",
                "type": "esp.device.fan",
                "primary": "Power",
                "params": [
                    _name(),
                    _power(),
                    # The direction type on a bool the example calls Swing.
                    _param(
                        "Swing",
                        "esp.param.direction",
                        "bool",
                        ui_type="esp.ui.toggle",
                    ),
                    # The standard speed param is 0-5; the example narrows it.
                    _param(
                        "Speed",
                        "esp.param.speed",
                        "int",
                        bounds=(1, 5, 1),
                        ui_type="esp.ui.slider",
                    ),
                ],
            },
            {
                "id": "Switch",
                "type": "esp.device.switch",
                "primary": "Power",
                "params": [_name(), _power()],
            },
            {
                "id": "Temp Sensor",
                "type": "esp.device.temperature-sensor",
                "primary": "Temperature",
                "params": [
                    _name(),
                    {
                        "id": "Temperature",
                        "type": "esp.param.temperature",
                        "data_type": "float",
                        "properties": ["read", "time_series"],
                        "bounds": {"min": 0.0, "max": 50.0, "step": 0.1},
                    },
                ],
            },
        ],
        "services": [],
    },
}
NEO_MULTI_DEVICE_EXAMPLE_PARAMS: dict[str, Any] = {
    "Light": {"Name": "Light", "Power": True, "Brightness": 50},
    "Fan": {"Name": "Fan", "Power": True, "Swing": False, "Speed": 3},
    "Switch": {"Name": "Switch", "Power": True},
    "Temp Sensor": {"Name": "Temp Sensor", "Temperature": 25.0},
}


def _resolve(
    config: dict[str, Any], params: dict[str, Any], group: str = GROUP_NEO
) -> tuple[dict[tuple[str, str], Any], Resolution]:
    """Resolve a Neo node against every shipped block of a set; bindings by entity.

    The set written for RainMaker Neo devices unless said: it is the one a Neo
    device is offered.
    """
    resolution = Resolution()
    bindings = resolve_bindings(
        config["node_id"],
        classic_node_config(config),
        params,
        shipped_registry(group),
        resolution,
    )
    return {(b.platform, b.key): b for b in bindings}, resolution


def _conflicts(resolution: Resolution, device_type: str) -> set[tuple[str, str]]:
    """Return what a device type's entities were left out over: (parameter, field)."""
    return {
        (conflict["param"], conflict["field"])
        for skipped in resolution.skipped
        if skipped["device_type"] == device_type
        for conflict in skipped.get("conflicts", [])
    }


def _left_out(resolution: Resolution) -> set[tuple[str, str]]:
    """Return the entities that were not created: (device type, entity name)."""
    return {(skipped["device_type"], skipped["name"]) for skipped in resolution.skipped}


def test_the_switch_example_is_a_switch() -> None:
    """The device, and the system service's buttons that Neo names as classic does."""
    bindings, resolution = _resolve(NEO_SWITCH, NEO_SWITCH_PARAMS)

    assert ("switch", "switch") in bindings
    assert ("button", "reboot") in bindings
    assert ("button", "factory_reset") in bindings
    assert ("button", "network_reset") in bindings
    assert resolution.unknown_types == []
    # The entity writes to the device by the name the node knows it by.
    assert bindings["switch", "switch"].device_name == "Switch"


def test_the_light_example_is_a_light() -> None:
    """The light, with every colour control the firmware offers."""
    bindings, resolution = _resolve(NEO_LIGHT_EXAMPLE, NEO_LIGHT_EXAMPLE_PARAMS)

    assert set(bindings["light", "lightbulb"].attributes) == {
        "state",
        "brightness",
        "color_temp_kelvin",
        "hue",
        "saturation",
        "color_mode",
    }
    assert not [
        skipped
        for skipped in resolution.skipped
        if skipped["device_type"] == "esp.device.lightbulb"
    ]


def _light_with_mode(**changed: Any) -> dict[str, Any]:
    """Return the light example with its Light Mode reported otherwise."""
    config = copy.deepcopy(NEO_LIGHT_EXAMPLE)
    light = config["config"]["devices"][0]
    mode = next(p for p in light["params"] if p["id"] == "Light Mode")
    mode.update(changed)
    return config


def test_light_mode_is_taken_with_the_range_neo_reports() -> None:
    """Neo's standard light mode is 1-2, and that is what the Neo product states."""
    bindings, _ = _resolve(NEO_LIGHT_EXAMPLE, NEO_LIGHT_EXAMPLE_PARAMS)

    mode = bindings["light", "lightbulb"].attributes["color_mode"]
    assert mode.span == (1.0, 2.0)


def test_the_light_example_is_not_a_classic_products_light() -> None:
    """Classic's light mode is 0-2: why a Neo device has products of its own."""
    bindings, resolution = _resolve(
        NEO_LIGHT_EXAMPLE, NEO_LIGHT_EXAMPLE_PARAMS, GROUP_CLASSIC
    )

    assert ("light", "lightbulb") not in bindings
    assert _conflicts(resolution, "esp.device.lightbulb") == {("Light Mode", "bounds")}


def test_a_light_mode_of_classics_range_is_not_the_neo_products() -> None:
    """The Neo product holds a device to Neo's range, as strictly as classic's does."""
    config = _light_with_mode(bounds={"min": 0, "max": 2, "step": 1})

    bindings, resolution = _resolve(config, NEO_LIGHT_EXAMPLE_PARAMS)

    assert ("light", "lightbulb") not in bindings
    assert _conflicts(resolution, "esp.device.lightbulb") == {("Light Mode", "bounds")}


def test_a_hidden_light_mode_is_not_the_neo_products() -> None:
    """The Neo product states the dropdown the examples report.

    Firmware that hides the param reports ``esp.ui.hidden`` and needs a
    profile of its own.
    """
    config = _light_with_mode(ui_type="esp.ui.hidden")

    bindings, resolution = _resolve(config, NEO_LIGHT_EXAMPLE_PARAMS)

    assert ("light", "lightbulb") not in bindings
    assert _conflicts(resolution, "esp.device.lightbulb") == {("Light Mode", "ui_type")}


def test_a_light_without_light_mode_is_still_a_light() -> None:
    """The param is optional: without it the other controls are kept."""
    config = copy.deepcopy(NEO_LIGHT_EXAMPLE)
    light = config["config"]["devices"][0]
    light["params"] = [p for p in light["params"] if p["id"] != "Light Mode"]

    bindings, _ = _resolve(config, NEO_LIGHT_EXAMPLE_PARAMS)

    assert set(bindings["light", "lightbulb"].attributes) == {
        "state",
        "brightness",
        "color_temp_kelvin",
        "hue",
        "saturation",
    }


def test_the_services_of_the_light_example() -> None:
    """What the node's services become, the light itself aside."""
    bindings, resolution = _resolve(NEO_LIGHT_EXAMPLE, NEO_LIGHT_EXAMPLE_PARAMS)

    assert {key for key in bindings if key != ("light", "lightbulb")} == {
        ("button", "reboot"),
        ("button", "factory_reset"),
        ("button", "network_reset"),
        ("text", "timezone"),
        ("text", "timezone_posix"),
    }
    assert resolution.unknown_types == []
    # The PoP the node reports about itself is not made into an entity.
    assert not any("local_control" in key for _, key in bindings)


def test_the_time_services_timestamp_is_no_entity() -> None:
    """Neo's ``Timestamp`` is an int64, there with ``TIME_CURRENT_TIME_PARAM``.

    It is a parameter with no entity on either SDK, so the data type classic
    reports for it (``int``) is not held against a Neo node.
    """
    config = copy.deepcopy(NEO_LIGHT_EXAMPLE)
    time_service = next(s for s in config["config"]["services"] if s["id"] == "Time")
    time_service["params"].append(_param("Timestamp", "esp.param.timestamp", "int64"))
    params = copy.deepcopy(NEO_LIGHT_EXAMPLE_PARAMS)
    params["Time"]["Timestamp"] = 0

    bindings, resolution = _resolve(config, params)

    assert ("text", "timezone") in bindings
    assert not any("time" in key and platform != "text" for platform, key in bindings)
    assert _conflicts(resolution, "esp.service.time") == set()


@pytest.mark.parametrize(
    ("param_id", "param_type", "button", "command"),
    [
        (
            "Network-Reset",
            "esp.param.network-reset",
            "network_reset",
            {"System": {"Network-Reset": True}},
        ),
        (
            "Wi-Fi-Reset",
            "esp.param.wifi-reset",
            "wifi_reset",
            {"System": {"Wi-Fi-Reset": True}},
        ),
    ],
)
def test_the_network_is_reset_under_the_name_the_firmware_gives_it(
    param_id: str, param_type: str, button: str, command: dict[str, Any]
) -> None:
    """Neo says Network-Reset and classic Wi-Fi-Reset; a node gets the one button."""
    config = copy.deepcopy(NEO_LIGHT_EXAMPLE)
    system = next(s for s in config["config"]["services"] if s["id"] == "System")
    system["params"] = [
        _param("Reboot", "esp.param.reboot", "bool"),
        _param(param_id, param_type, "bool"),
        _param("Factory-Reset", "esp.param.factory-reset", "bool"),
    ]

    bindings, _ = _resolve(config, NEO_LIGHT_EXAMPLE_PARAMS)

    resets = {key for platform, key in bindings if key.endswith("_reset")}
    assert resets == {"factory_reset", button}
    assert bindings["button", button].commands({"press": True}) == command


def test_the_four_devices_of_the_multi_device_example() -> None:
    """A light, a fan, a switch and a temperature sensor."""
    bindings, resolution = _resolve(
        NEO_MULTI_DEVICE_EXAMPLE, NEO_MULTI_DEVICE_EXAMPLE_PARAMS
    )

    assert {key: binding.device_name for key, binding in bindings.items()} == {
        ("light", "lightbulb"): "Light",
        ("fan", "fan"): "Fan",
        ("switch", "switch"): "Switch",
        ("sensor", "temperature"): "Temp Sensor",
    }
    assert set(bindings["light", "lightbulb"].attributes) == {"state", "brightness"}
    assert _left_out(resolution) == set()


def test_the_fan_example_is_driven_in_the_speed_range_it_reports() -> None:
    """The example's 1-5 is the range the Neo product states for the fan."""
    bindings, _ = _resolve(NEO_MULTI_DEVICE_EXAMPLE, NEO_MULTI_DEVICE_EXAMPLE_PARAMS)
    fan = bindings["fan", "fan"]

    assert set(fan.attributes) == {"state", "percentage"}
    assert fan.attributes["percentage"].span == (1.0, 5.0)


def test_the_fan_examples_swing_is_left_alone() -> None:
    """The product declares no Swing: the fan is made without it, and nothing else is.

    The example's Swing is a bool carrying the direction type, which is not
    the fan's Direction: that one is matched by its name.
    """
    bindings, resolution = _resolve(
        NEO_MULTI_DEVICE_EXAMPLE, NEO_MULTI_DEVICE_EXAMPLE_PARAMS
    )
    fan = bindings["fan", "fan"]

    assert "direction" not in fan.attributes
    assert ("switch", "swing") not in bindings
    assert _conflicts(resolution, "esp.device.fan") == set()


def test_the_fan_example_is_not_a_classic_products_fan() -> None:
    """Classic's speed is 0-5."""
    bindings, resolution = _resolve(
        NEO_MULTI_DEVICE_EXAMPLE, NEO_MULTI_DEVICE_EXAMPLE_PARAMS, GROUP_CLASSIC
    )

    assert ("fan", "fan") not in bindings
    assert _conflicts(resolution, "esp.device.fan") == {("Speed", "bounds")}


def test_a_speed_from_zero_is_not_the_neo_products() -> None:
    """A Neo fan is held to 1-5; ``esp_rmaker_speed_param_create`` alone gives 0-5."""
    config = copy.deepcopy(NEO_MULTI_DEVICE_EXAMPLE)
    fan = next(d for d in config["config"]["devices"] if d["id"] == "Fan")
    speed = next(p for p in fan["params"] if p["id"] == "Speed")
    speed["bounds"] = {"min": 0, "max": 5, "step": 1}

    bindings, resolution = _resolve(config, NEO_MULTI_DEVICE_EXAMPLE_PARAMS)

    assert ("fan", "fan") not in bindings
    assert _conflicts(resolution, "esp.device.fan") == {("Speed", "bounds")}


def test_a_switch_with_dim_is_the_switch_and_nothing_is_reported_missing() -> None:
    """The Neo switch is ``esp_rmaker_switch_device_create``: a Power, and no Dim.

    Dim, which the matter_switch example adds, is not declared: the switch is
    made either way, and nothing is reported missing.
    """
    config = copy.deepcopy(NEO_MULTI_DEVICE_EXAMPLE)
    switch = next(d for d in config["config"]["devices"] if d["id"] == "Switch")
    switch["params"].append(
        _param(
            "Dim",
            "esp.param.dim",
            "int",
            unit="percent",
            bounds=(0, 100, 1),
            ui_type="esp.ui.slider",
        )
    )
    params = copy.deepcopy(NEO_MULTI_DEVICE_EXAMPLE_PARAMS)
    params["Switch"]["Dim"] = 40

    bindings, resolution = _resolve(config, params)

    assert bindings["switch", "switch"].device_name == "Switch"
    assert ("number", "dim") not in bindings
    assert _left_out(resolution) == set()


def _temperature_in(unit: str | None) -> dict[str, Any]:
    """Return the four-device node with its temperature as the standard creator makes it.

    ``esp_rmaker_temperature_param_create`` reports a text field in Celsius.
    """
    config = copy.deepcopy(NEO_MULTI_DEVICE_EXAMPLE)
    sensor = next(
        device
        for device in config["config"]["devices"]
        if device["id"] == "Temp Sensor"
    )
    temperature = {
        "id": "Temperature",
        "type": "esp.param.temperature",
        "data_type": "float",
        "properties": ["read", "time_series"],
        "ui_type": "esp.ui.text",
    }
    if unit:
        temperature["unit"] = unit
    sensor["params"] = [_name(), temperature]
    return config


def _temperature_reporting(unit: Any) -> dict[str, Any]:
    """Return the multi-device example with ``unit`` on its temperature, as given."""
    config = _temperature_in(None)
    if unit is not None:
        sensor = next(
            device
            for device in config["config"]["devices"]
            if device["id"] == "Temp Sensor"
        )
        sensor["params"][1]["unit"] = unit
    return config


@pytest.mark.parametrize("reported", [None, "celsius", "Celsius", "furlongs", 7])
def test_a_temperature_is_in_the_unit_the_profile_states(reported: Any) -> None:
    """The unit shown is the profile's, as on classic RainMaker.

    The standard temperature parameter reports ``celsius``, which is the
    profile's unit; a device that reports none, or a name that is not one of
    Neo's, is not compared.
    """
    bindings, resolution = _resolve(
        _temperature_reporting(reported), NEO_MULTI_DEVICE_EXAMPLE_PARAMS
    )

    assert bindings["sensor", "temperature"].unit == "°C"
    assert _left_out(resolution) == set()


@pytest.mark.parametrize("reported", ["fahrenheit", "kelvin", "percent", "°F"])
def test_a_temperature_in_another_unit_is_not_shown_as_celsius(reported: Any) -> None:
    """A reading in another unit would be shown under the wrong one, so it has no entity.

    Firmware that reports another unit needs a product of its own, stating it.
    """
    bindings, resolution = _resolve(
        _temperature_reporting(reported), NEO_MULTI_DEVICE_EXAMPLE_PARAMS
    )

    assert ("sensor", "temperature") not in bindings
    conflict = next(
        entity for entity in resolution.skipped if entity["key"] == "temperature"
    )
    assert conflict["conflicts"] == [
        {
            "attribute": "state",
            "param": "Temperature",
            "field": "unit",
            "declared": "°C",
            "reported": reported,
        }
    ]


def test_the_examples_report_no_indexed_param() -> None:
    """No standard creator and no example sets ``PROP_FLAG_INDEXED``.

    So the Neo products state read and write, as the examples report.
    """
    for example in (NEO_SWITCH, NEO_LIGHT_EXAMPLE, NEO_MULTI_DEVICE_EXAMPLE):
        for device in example["config"]["devices"]:
            for param in device["params"]:
                assert "indexed" not in param["properties"], param["id"]


def test_a_param_firmware_marked_indexed_is_not_the_products_param() -> None:
    """``indexed`` is compared like read and write: reported and not stated differs.

    The properties are those of the Neo repository's varied-types sample light.
    """
    config = copy.deepcopy(NEO_MULTI_DEVICE_EXAMPLE)
    for device in config["config"]["devices"]:
        for param in device["params"]:
            if "write" in param["properties"] and param["id"] != "Name":
                param["properties"] = ["read", "write", "time_series", "indexed"]

    bindings, resolution = _resolve(config, NEO_MULTI_DEVICE_EXAMPLE_PARAMS)

    # Only the read-only temperature is as the product states it.
    assert set(bindings) == {("sensor", "temperature")}
    assert _conflicts(resolution, "esp.device.switch") == {("Power", "properties")}
