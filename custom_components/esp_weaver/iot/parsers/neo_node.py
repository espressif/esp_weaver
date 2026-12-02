# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""A RainMaker Neo node config, put into the shape a classic one has.

Neo differs from classic in three ways, all handled here:

- the document is ``{"node_id": ..., "config": {...}}``;
- devices, services and params are identified by ``id``, not ``name``;
- allowed values are ``valid_values``, a list of
  ``{"value": ..., "label": ...}``, not ``valid_strs``.

The Neo keys are kept beside the classic ones.
"""

from typing import Any, Final

from ..specs.keys import KEY_DEVICES, KEY_NAME, KEY_VALUE

KEY_NEO_CONFIG: Final[str] = "config"
KEY_NEO_ID: Final[str] = "id"
KEY_NEO_VALID_VALUES: Final[str] = "valid_values"
KEY_SERVICES: Final[str] = "services"
KEY_PARAM_LIST: Final[str] = "params"
KEY_DATA_TYPE: Final[str] = "data_type"
KEY_VALID_STRS: Final[str] = "valid_strs"
DATA_TYPE_STRING: Final[str] = "string"


def _named(entry: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of one entry whose ``name`` is its ``id``, unless it has one."""
    named = dict(entry)
    if KEY_NAME not in named and isinstance(named.get(KEY_NEO_ID), str):
        named[KEY_NAME] = named[KEY_NEO_ID]
    return named


def _classic_param(param: Any) -> Any:
    """Return one param with its name, and its allowed strings where it has any."""
    if not isinstance(param, dict):
        return param
    shaped = _named(param)

    allowed = shaped.get(KEY_NEO_VALID_VALUES)
    if (
        KEY_VALID_STRS not in shaped
        and shaped.get(KEY_DATA_TYPE) == DATA_TYPE_STRING
        and isinstance(allowed, list)
    ):
        # Only a string param: classic has no word for what an integer's
        # values mean, and the labels stay under ``valid_values`` for those.
        strings = [
            item[KEY_VALUE]
            for item in allowed
            if isinstance(item, dict) and isinstance(item.get(KEY_VALUE), str)
        ]
        if strings:
            shaped[KEY_VALID_STRS] = strings
    return shaped


def _classic_entry(entry: Any) -> Any:
    """Return one device or service with its name, and its params with theirs."""
    if not isinstance(entry, dict):
        return entry
    shaped = _named(entry)
    params = shaped.get(KEY_PARAM_LIST)
    if isinstance(params, list):
        shaped[KEY_PARAM_LIST] = [_classic_param(param) for param in params]
    return shaped


def classic_node_config(document: dict[str, Any]) -> dict[str, Any]:
    """Return a Neo ``get_config`` answer in the classic shape.

    A document without the ``config`` wrapper is taken as it is.
    """
    inner = document.get(KEY_NEO_CONFIG)
    config = dict(inner) if isinstance(inner, dict) else dict(document)

    for section in (KEY_DEVICES, KEY_SERVICES):
        entries = config.get(section)
        if isinstance(entries, list):
            config[section] = [_classic_entry(entry) for entry in entries]
    return config
