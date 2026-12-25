# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The integration's one service, ``esp_weaver.reload``."""

import asyncio
from typing import Any

import probatio

from homeassistant.const import SERVICE_RELOAD
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .profiles import (
    async_import_profile,
    async_refresh_catalog,
    async_sync_binding_issues,
)

ATTR_URL = "url"
ATTR_FILENAME = "filename"
ATTR_OVERWRITE = "overwrite"
ATTR_FILE = "file"
ATTR_PROFILES = "profiles"

# All fields optional: empty re-reads the profile directory (which is how
# "Reload all YAML configuration" calls it), a URL downloads a profile first.
RELOAD_SCHEMA = probatio.Schema(
    {
        probatio.Optional(ATTR_URL): probatio.All(cv.url, probatio.Length(max=2048)),
        probatio.Optional(ATTR_FILENAME): cv.string,
        probatio.Optional(ATTR_OVERWRITE, default=False): cv.boolean,
    }
)


async def _async_handle_reload(call: ServiceCall) -> ServiceResponse:
    """Handle esp_weaver.reload, with or without a profile to fetch."""
    hass = call.hass
    response: dict[str, Any] = {}

    if url := call.data.get(ATTR_URL):
        path = await async_import_profile(
            hass,
            url,
            call.data.get(ATTR_FILENAME),
            call.data.get(ATTR_OVERWRITE, False),
        )
        response[ATTR_FILE] = str(path)
    elif call.data.get(ATTR_FILENAME):
        # Naming a file to write without saying where to fetch it from is a
        # half-filled form, and reloading anyway would look like it worked.
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="reload_filename_without_url",
        )

    # Rereading picks up edited or added files. It changes no binding, but
    # raises the repair offering new content to the devices on a product.
    catalog = await async_refresh_catalog(hass)
    async_sync_binding_issues(hass, catalog)
    await asyncio.gather(
        *(
            hass.config_entries.async_reload(entry.entry_id)
            for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        )
    )

    # Home Assistant rejects a None response when one was asked for.
    response[ATTR_PROFILES] = [c.id for c in catalog.sorted()]
    return response


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration-wide service.

    Named ``reload`` so Developer tools' "Reload all YAML configuration"
    includes it. Admin only, because it fetches a URL of the caller's choosing
    and writes into the configuration directory; Home Assistant enforces that
    only for signed-in users, so automations and the reload sweep are unaffected.
    """
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_RELOAD,
        _async_handle_reload,
        schema=RELOAD_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
