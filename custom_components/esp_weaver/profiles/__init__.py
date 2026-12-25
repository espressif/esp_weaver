# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Device profiles: products, the catalog they are offered from, and bindings.

A profile is the only place the mapping from RainMaker devices to Home
Assistant entities is expressed; no platform hardcodes a device type or
parameter name. Each device is bound to exactly one product, chosen when it
was added. Only what the rest of the integration uses is exported here.
"""

from aioespweaver.profiles.binding import EntityBinding, ParamBinding, ThresholdRole
from aioespweaver.profiles.fit import MISFIT_MODEL, misfit, reported_model, sdk_misfit
from aioespweaver.profiles.preview import build_preview, setup_report
from aioespweaver.profiles.product import (
    CATEGORY_ORDER,
    SOURCE_CACHED,
    SOURCE_LOCAL,
    SOURCE_ORDER,
    ProductCandidate,
    category_of,
)
from aioespweaver.profiles.resolver import resolve_bindings
from aioespweaver.profiles.schema import (
    INTEGER_DATA_TYPES,
    MODEL_GENERIC,
    THRESHOLD_END_MIN,
)
from aioespweaver.profiles.selection import DeviceIdentity, ProfileBinding

from .catalog import (
    ProductLine,
    ProfileCatalog,
    async_get_catalog,
    async_refresh_catalog,
)
from .download import MAX_PROFILE_SIZE
from .importer import async_import_profile, async_save_profile
from .loader import CUSTOM_PROFILE_DIR, PROFILE_DIR
from .selection import (
    ISSUE_DATA_HASH,
    ISSUE_DATA_PRODUCT,
    ISSUE_DATA_SDK,
    ISSUE_DATA_SOURCE,
    OPTION_PROFILE,
    ProfileMissingError,
    async_bind,
    async_keep,
    async_prune_store,
    async_registry_for_candidate,
    async_registry_for_entry,
    async_stored_product_for_entry,
    async_sync_binding_issues,
    binding_of,
    entries_to_update,
    options_with_binding,
)

__all__ = [
    "CATEGORY_ORDER",
    "CUSTOM_PROFILE_DIR",
    "INTEGER_DATA_TYPES",
    "ISSUE_DATA_HASH",
    "ISSUE_DATA_PRODUCT",
    "ISSUE_DATA_SDK",
    "ISSUE_DATA_SOURCE",
    "MAX_PROFILE_SIZE",
    "MISFIT_MODEL",
    "MODEL_GENERIC",
    "OPTION_PROFILE",
    "PROFILE_DIR",
    "SOURCE_CACHED",
    "SOURCE_LOCAL",
    "SOURCE_ORDER",
    "THRESHOLD_END_MIN",
    "DeviceIdentity",
    "EntityBinding",
    "ParamBinding",
    "ProductCandidate",
    "ProductLine",
    "ProfileBinding",
    "ProfileCatalog",
    "ProfileMissingError",
    "ThresholdRole",
    "async_bind",
    "async_get_catalog",
    "async_import_profile",
    "async_keep",
    "async_prune_store",
    "async_refresh_catalog",
    "async_registry_for_candidate",
    "async_registry_for_entry",
    "async_save_profile",
    "async_stored_product_for_entry",
    "async_sync_binding_issues",
    "binding_of",
    "build_preview",
    "category_of",
    "entries_to_update",
    "misfit",
    "options_with_binding",
    "reported_model",
    "resolve_bindings",
    "sdk_misfit",
    "setup_report",
]
