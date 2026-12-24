# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Names shared by the config and options flows; all resolve against strings.json."""

from typing import Final

# The step ids. Each one names a form in strings.json, so the two have to agree.
STEP_USER: Final = "user"
STEP_DEVICE_SETUP: Final = "device_setup"
STEP_POP_INPUT: Final = "pop_input"
# Which product the device is: the vendor, then one of its products, asked
# before the device is reached. The options flow shows the same two steps
# (its first step is `init`).
STEP_PROFILE_VENDOR: Final = "profile_vendor"
STEP_PROFILE_SELECT: Final = "profile_select"
STEP_INIT: Final = "init"
# Shown when the device, once read, reports another model. The only way on
# is another product.
STEP_DEVICE_MISMATCH: Final = "device_mismatch"
# The choice under a form that has a step before it: go on with what was
# picked, or back. Home Assistant's dialogs have no back button, so the forms
# carry their own.
SELECTOR_NAV_ACTION: Final = "nav_action"
NAV_ACTION_NEXT: Final = "next"
NAV_ACTION_BACK: Final = "back"

# The errors a step can put on a field, and the reasons a flow can abort. Both
# resolve against strings.json.
ERROR_POP_REQUIRED: Final = "pop_required"
ERROR_INVALID_POP: Final = "invalid_pop"
ERROR_INVALID_DEVICE: Final = "invalid_device_selection"
ERROR_CANNOT_CONNECT: Final = "cannot_connect"
ERROR_PROFILE_IMPORT_FAILED: Final = "profile_import_failed"
# The chosen product is not in the list any more.
ERROR_PROFILE_UNKNOWN: Final = "profile_unknown"
ERROR_VENDOR_UNKNOWN: Final = "vendor_unknown"
ABORT_NO_DEVICES: Final = "no_devices_found"
# The picked device never said what security it runs, so there is no telling
# whether to ask for a PoP; the flow ends rather than guess.
ABORT_SECURITY_UNKNOWN: Final = "security_unknown"
# The device was reached but never said what it is made of, so no product can
# be rehearsed against it and it is not added.
ABORT_NODE_UNREAD: Final = "node_unread"
# The chosen product could not be rehearsed against the node (logged with a
# traceback). Nothing is bound on a choice nobody has seen the result of.
ABORT_SUMMARY_FAILED: Final = "summary_failed"
# Devices were found, but none of them is the chosen product's - or none said
# what it is, which older firmware does not.
ABORT_NO_FITTING_DEVICES: Final = "no_fitting_devices"

# Why an import was refused. Each is both the exception's translation key and
# a form error; anything raised with a key not listed here falls back to the
# generic line rather than showing a bare key.
PROFILE_IMPORT_ERRORS: Final[frozenset[str]] = frozenset(
    {
        "import_bad_filename",
        "import_exists",
        "import_write_failed",
        "upload_expired",
        "upload_invalid",
        "upload_not_text",
        "upload_too_large",
        "upload_unreadable",
    }
)
ABORT_NO_NEW_DEVICES: Final = "no_new_devices_found"

# Form fields, and the placeholders a step's text is filled in with. Each field
# names a key in strings.json, so the two have to agree.
FIELD_ACTION: Final = "action"
FIELD_SELECTED_DEVICE: Final = "selected_device"
FIELD_VENDOR: Final = "vendor"
FIELD_PROFILE: Final = "profile"
# The first step: a profile of the user's own to import.
FIELD_PROFILE_FILE: Final = "profile_file"
FIELD_OVERWRITE: Final = "overwrite"
PLACEHOLDER_DEVICE_NAME: Final = "device_name"
PLACEHOLDER_FILENAME: Final = "filename"
PLACEHOLDER_ERROR: Final = "error"
PLACEHOLDER_RESULT: Final = "result"
PLACEHOLDER_COUNT: Final = "count"
PLACEHOLDER_ROWS: Final = "rows"
PLACEHOLDER_PRODUCT: Final = "product"
PLACEHOLDER_PRODUCT_COUNT: Final = "product_count"
PLACEHOLDER_CURRENT: Final = "current"
PLACEHOLDER_VENDOR: Final = "vendor"
PLACEHOLDER_VENDOR_COUNT: Final = "vendor_count"
PLACEHOLDER_FOUND: Final = "found"
PLACEHOLDER_MATCHED: Final = "matched"
PLACEHOLDER_SILENT_NOTE: Final = "silent_note"
PLACEHOLDER_REPORTED_MODEL: Final = "reported_model"
PLACEHOLDER_REASON: Final = "reason"

# Stands in for a table cell or a list with nothing in it. A dash rather than a
# word, so that it reads the same in every language the form is shown in.
NOTHING: Final = "—"

# What the upload dialog offers: both extensions plus the media types
# browsers attach to them.
PROFILE_FILE_ACCEPT: Final = ".yaml,.yml,text/yaml,application/x-yaml,text/plain"

# Fragments rendered on the server (see helpers.translations): labels of
# dynamic list entries and pieces spliced into a step description.
MESSAGE_PROFILE_IMPORTED: Final = "profile_imported"
MESSAGE_DEVICES_MATCHED: Final = "devices_matched"
# What a device is called when nothing says what it is: the device list's
# line for firmware that advertises no model, and the entry title when the
# node names nothing. Never a vendor's name - the products are many vendors'
# - and never the node id, which means nothing to the user.
MESSAGE_OTHER_DEVICE: Final = "other_device"
MESSAGE_OTHER_DEVICES: Final = "other_devices"

# Security detection connects to each discovered device: a per-device timeout
# and an overall backstop.
SECURITY_DETECT_TIMEOUT: Final = 5.0
SECURITY_DETECT_TOTAL_TIMEOUT: Final = 10.0

# Source labels for the product list, from the common catalogue.
MESSAGE_SOURCE_PREFIX: Final = "source_"
# Why a device read in full is not the chosen product's: one sentence per
# reason aioespweaver.profiles.fit can give, from the common catalogue.
MESSAGE_MISMATCH_PREFIX: Final = "mismatch_"
