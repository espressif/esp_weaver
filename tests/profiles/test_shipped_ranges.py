# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test that a range the shipped profiles name is the one the device must report.

A shipped profile names the range the reference firmware reports. Firmware
that reports another loses the entity; one that reports none gets the
profile's. The same holds in both sets, classic and Neo. The device below is
built from a shipped block, so it differs only in the range under test.

The parameters are listed by their classic names; a Neo file names the ones
over Neo's 15 bytes by a shorter id (``neo_names``).
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.esp_weaver.profiles.product import GROUP_CLASSIC, GROUP_NEO
from custom_components.esp_weaver.profiles.resolver import (
    REASON_CONFLICT,
    Resolution,
    resolve_bindings,
)
from tests.conftest import shipped_registry
from tests.profiles.neo_names import neo_param_id

SHIPPED = (
    Path(__file__).resolve().parents[2]
    / "custom_components"
    / "esp_weaver"
    / "device_profiles"
    / "espressif"
)

# A product's file has one name under classic/ and under neo/.
_FILE_OF = {GROUP_CLASSIC: "{}.yaml", GROUP_NEO: "{}.yaml"}

# A value of each data type, for the params report of a device built here.
_VALUES: dict[str, Any] = {"bool": False, "int": 0, "float": 0.0, "string": ""}

# Parameters whose range is the hardware's or the product's, by shipped
# product: (parameter by its classic name, a range other than the one the
# profile names for it).
_HARDWARE_RANGES: dict[str, list[tuple[str, tuple[float, float, float]]]] = {
    "light": [("CCT", (2000, 7000, 50))],
    "lightbulb": [("CCT", (2000, 7000, 50))],
    "speaker": [("Volume", (0, 100, 5))],
    "tv": [("Volume", (0, 100, 5))],
    "water_heater_control": [("Setpoint Temperature", (35, 60, 5))],
    "binary_sensor": [
        ("debounce_time", (5, 500, 5)),
        ("report_interval", (50, 5000, 50)),
    ],
    "humidity_sensor": [
        ("humidity_min_threshold", (5, 45, 5)),
        ("humidity_max_threshold", (55, 95, 5)),
        ("temp_min_threshold", (-40, 0, 2)),
        ("temp_max_threshold", (20, 90, 2)),
        ("update_interval", (1, 3600, 1)),
    ],
    "sensor": [
        ("temp_min_threshold", (-40, 0, 2)),
        ("temp_max_threshold", (20, 90, 2)),
        ("humidity_min_threshold", (5, 45, 5)),
        ("humidity_max_threshold", (55, 95, 5)),
        ("illuminance_min_threshold", (1, 50, 1)),
        ("illuminance_max_threshold", (500, 50000, 500)),
        ("pressure_min_threshold", (800, 950, 5)),
        ("pressure_max_threshold", (1050, 1200, 5)),
        ("co2_min_threshold", (400, 600, 10)),
        ("co2_max_threshold", (1000, 5000, 100)),
        ("voc_min_threshold", (10, 100, 5)),
        ("voc_max_threshold", (200, 2000, 50)),
        ("pm25_min_threshold", (1, 20, 1)),
        ("pm25_max_threshold", (35, 500, 5)),
        ("update_interval", (1, 3600, 1)),
    ],
}

_GROUPS = (GROUP_CLASSIC, GROUP_NEO)

_PRODUCTS = [
    pytest.param(group, name, id=f"{group}:{name}")
    for group in _GROUPS
    for name in sorted(_HARDWARE_RANGES)
]


def _named(group: str, param: str) -> str:
    """Return the name a set's file reads a parameter by."""
    return neo_param_id(param) if group == GROUP_NEO else param


_CASES = [
    pytest.param(
        group, name, _named(group, param), bounds, id=f"{group}:{name}:{param}"
    )
    for group in _GROUPS
    for name, params in _HARDWARE_RANGES.items()
    for param, bounds in params
]


def _device_block(group: str, name: str) -> dict[str, Any]:
    """Return the one device block a shipped product of a set declares."""
    path = SHIPPED / group / _FILE_OF[group].format(name)
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    (block,) = document["devices"]
    return dict(block)


def _declared(block: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return what a block says of each parameter it reads, by parameter name.

    A parameter two entities read is described by both together: one may name
    its range and the other leave it out.
    """
    declared: dict[str, dict[str, Any]] = {}
    for entity in block["entities"]:
        for group in ("attributes", "extra_attributes"):
            for attribute in (entity.get(group) or {}).values():
                known = declared.setdefault(attribute["param"], {})
                for key, value in attribute.items():
                    known.setdefault(key, value)
    return declared


def _firmware(
    block: dict[str, Any], ranges: dict[str, tuple[float, float, float] | None]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the config and params of a node that reports a block as written.

    ``ranges`` replaces the range of the parameters it names; None for a
    parameter the node reports no range of.
    """
    params = []
    values: dict[str, Any] = {}
    for name, attribute in _declared(block).items():
        param: dict[str, Any] = {"name": name}
        for key in ("type", "data_type", "ui_type", "properties"):
            if key in attribute:
                param[key] = attribute[key]
        if "options" in attribute:
            param["valid_strs"] = list(attribute["options"])
        if name in ranges:
            if (bounds := ranges[name]) is not None:
                param["bounds"] = dict(zip(("min", "max", "step"), bounds, strict=True))
        elif "bounds" in attribute:
            param["bounds"] = dict(attribute["bounds"])
        params.append(param)
        values[name] = _VALUES.get(attribute.get("data_type", "string"), "")

    config = {
        "node_id": "node",
        "info": {"name": "Device", "fw_version": "1.0", "type": block["type"]},
        "devices": [{"name": "Device", "type": block["type"], "params": params}],
        "services": [],
    }
    return config, {"Device": values}


def _spans(
    group: str,
    block: dict[str, Any],
    ranges: dict[str, tuple[float, float, float] | None],
) -> tuple[dict[str, tuple[float, float] | None], Resolution]:
    """Resolve the firmware of a block; return the range each parameter was bound with."""
    config, params = _firmware(block, ranges)
    resolution = Resolution()
    bindings = resolve_bindings(
        "node", config, params, shipped_registry(group), resolution
    )
    spans = {
        bound.param: bound.span
        for binding in bindings
        for bound in (*binding.attributes.values(), *binding.extra_attributes.values())
    }
    return spans, resolution


def _range_conflicts(resolution: Resolution) -> set[str]:
    """Return the entities left out over a parameter's range, by name."""
    return {
        skipped["name"]
        for skipped in resolution.skipped
        if skipped["reason"] == REASON_CONFLICT
        and any(conflict["field"] == "bounds" for conflict in skipped["conflicts"])
    }


def _naming_a_range(block: dict[str, Any], param: str) -> set[str]:
    """Return the entities of a block that name a range for a parameter, by name."""
    return {
        entity["name"]
        for entity in block["entities"]
        for group in ("attributes", "extra_attributes")
        for attribute in (entity.get(group) or {}).values()
        if attribute["param"] == param and "bounds" in attribute
    }


@pytest.mark.parametrize(("group", "name"), _PRODUCTS)
def test_a_firmware_written_to_the_profile_gets_every_entity(
    group: str, name: str
) -> None:
    """The device these tests build is one the profile takes whole."""
    block = _device_block(group, name)

    spans, resolution = _spans(group, block, {})

    assert set(spans) == set(_declared(block))
    assert resolution.skipped == []


@pytest.mark.parametrize(("group", "name", "param", "bounds"), _CASES)
def test_a_firmware_with_another_range_loses_the_entity(
    group: str, name: str, param: str, bounds: tuple[float, float, float]
) -> None:
    """A range other than the profile's is a conflict, and the entity is not created.

    Every entity that names the range, and no other: an entity that reads the
    parameter without naming a range has nothing to hold against the device.
    """
    block = _device_block(group, name)

    _, resolution = _spans(group, block, {param: bounds})

    assert _naming_a_range(block, param)
    assert _range_conflicts(resolution) == _naming_a_range(block, param)


@pytest.mark.parametrize(("group", "name", "param", "bounds"), _CASES)
def test_the_range_under_test_is_not_the_one_the_profile_names(
    group: str, name: str, param: str, bounds: tuple[float, float, float]
) -> None:
    """Otherwise the test above would not be about a firmware that differs."""
    declared = _declared(_device_block(group, name))[param]["bounds"]

    assert (declared["min"], declared["max"]) != (bounds[0], bounds[1])


@pytest.mark.parametrize(
    ("group", "name", "param"), [case.values[:3] for case in _CASES]
)
def test_a_firmware_that_reports_no_range_gets_the_one_the_profile_names(
    group: str, name: str, param: str
) -> None:
    """The profile's range stands for a firmware that names none."""
    block = _device_block(group, name)
    declared = _declared(block)[param]["bounds"]

    spans, resolution = _spans(group, block, {param: None})

    assert spans[param] == (float(declared["min"]), float(declared["max"]))
    assert _range_conflicts(resolution) == set()
