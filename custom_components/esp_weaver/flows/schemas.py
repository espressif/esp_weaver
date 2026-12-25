# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The forms the flows show, as probatio schemas."""

from typing import Any, Final

import probatio

from homeassistant.helpers import selector

from ..const import CONF_CUSTOM_POP
from .const import (
    FIELD_ACTION,
    FIELD_OVERWRITE,
    FIELD_PROFILE_FILE,
    NAV_ACTION_BACK,
    NAV_ACTION_NEXT,
    PROFILE_FILE_ACCEPT,
    SELECTOR_NAV_ACTION,
)

# The first step's form: a profile of the user's own to import. Skippable:
# everything is optional.
PROFILE_IMPORT_SCHEMA: Final = probatio.Schema(
    {
        probatio.Optional(FIELD_PROFILE_FILE): selector.FileSelector(
            selector.FileSelectorConfig(accept=PROFILE_FILE_ACCEPT)
        ),
        probatio.Optional(FIELD_OVERWRITE, default=False): bool,
    }
)

# Under every form that has a step before it: go on, or back. A dropdown of
# its own, set to going on, so that the usual path is pick and submit and the
# way back is there without two radio buttons under every form. The form's
# own field is optional so that going back needs nothing picked; going on
# with it empty is refused by the step.
NAV_ACTION_FIELD: Final[dict[probatio.Marker, Any]] = {
    probatio.Required(FIELD_ACTION, default=NAV_ACTION_NEXT): selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[NAV_ACTION_NEXT, NAV_ACTION_BACK],
            translation_key=SELECTOR_NAV_ACTION,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    ),
}

POP_INPUT_SCHEMA: Final = probatio.Schema(
    {
        # `new-password` keeps the browser's password manager from filling in
        # the Home Assistant login; browsers ignore `off` on password fields.
        probatio.Optional(CONF_CUSTOM_POP, default=""): selector.TextSelector(
            selector.TextSelectorConfig(
                type=selector.TextSelectorType.PASSWORD,
                autocomplete="new-password",
            )
        ),
        **NAV_ACTION_FIELD,
    }
)
