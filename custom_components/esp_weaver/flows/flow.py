# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The config flow: import a profile, choose a product, then reach the device.

Step ownership is split across cooperative mixins:

- ``LocalDiscoverySteps`` — mDNS list, security/PoP, local pending entry
- ``BindingSteps`` / ``ProfileChoiceMixin`` (via local) — product picker and
  binding

``ESPWeaverConfigFlow`` only owns the first steps (profile import, vendor and
product).
"""

import logging
from pathlib import Path
from typing import Any, override

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntry, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..const import DOMAIN
from ..profiles import MAX_PROFILE_SIZE, async_save_profile
from .const import (
    ERROR_PROFILE_IMPORT_FAILED,
    FIELD_ACTION,
    FIELD_OVERWRITE,
    FIELD_PROFILE,
    FIELD_PROFILE_FILE,
    FIELD_VENDOR,
    MESSAGE_PROFILE_IMPORTED,
    NAV_ACTION_BACK,
    PLACEHOLDER_ERROR,
    PLACEHOLDER_FILENAME,
    PROFILE_IMPORT_ERRORS,
    STEP_PROFILE_SELECT,
    STEP_PROFILE_VENDOR,
    STEP_USER,
)
from .local import LocalDiscoverySteps
from .options import ESPWeaverOptionsFlow
from .schemas import PROFILE_IMPORT_SCHEMA

_LOGGER = logging.getLogger(__name__)


class ESPWeaverConfigFlow(LocalDiscoverySteps, domain=DOMAIN):
    """Handle a config flow for ESP-Weaver integration."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        super().__init__()
        # Name of the profile imported on the first step, reported on the next.
        self._imported: str = ""

    async def _async_imported(self) -> str:
        """Return the line confirming an import, empty if there was none."""
        if not self._imported:
            return ""
        line = await self._async_message(
            MESSAGE_PROFILE_IMPORTED, filename=self._imported
        )
        # The paragraph break belongs here, not in the string: translation
        # strings may not start or end with whitespace.
        return f"{line}\n\n"

    @staticmethod
    def _import_error(err: HomeAssistantError) -> tuple[str, dict[str, str]]:
        """Return the form error key for a refused import, and its placeholders."""
        key = err.translation_key or ""
        if err.translation_domain != DOMAIN or key not in PROFILE_IMPORT_ERRORS:
            return ERROR_PROFILE_IMPORT_FAILED, {PLACEHOLDER_ERROR: str(err)}
        return key, dict(err.translation_placeholders or {})

    async def _async_store_profile(self, file_id: str, overwrite: bool) -> Path:
        """Read one uploaded file and write it into the profile directory.

        Filed under the name it had on the user's computer.

        Raises:
            HomeAssistantError: The upload is gone, too large, unreadable, or
                not a usable profile; nothing is written. Each carries a
                translation key for the form.
        """

        def _consume() -> tuple[str, str]:
            """Take the upload, which also deletes it. Blocking."""
            with process_uploaded_file(self.hass, file_id) as uploaded:
                # Uploads may be far larger than any profile; check the size
                # before reading.
                if uploaded.stat().st_size > MAX_PROFILE_SIZE:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN,
                        translation_key="upload_too_large",
                        translation_placeholders={
                            PLACEHOLDER_FILENAME: uploaded.name,
                            "limit": str(MAX_PROFILE_SIZE // 1024),
                        },
                    )
                return uploaded.name, uploaded.read_text(encoding="utf-8")

        try:
            name, content = await self.hass.async_add_executor_job(_consume)
        # Before ValueError, which it is a subclass of.
        except UnicodeDecodeError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="upload_not_text",
            ) from err
        except ServiceValidationError:
            # Raised by _consume itself, already carrying its own key.
            raise
        except ValueError as err:
            # The temporary file is dropped when Home Assistant restarts, so a
            # form left open across one lands here.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="upload_expired",
            ) from err
        except OSError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="upload_unreadable",
                translation_placeholders={PLACEHOLDER_ERROR: str(err)},
            ) from err

        return await async_save_profile(self.hass, name, content, overwrite)

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> OptionsFlow:
        """Get the options flow for this handler."""
        return ESPWeaverOptionsFlow()

    @override
    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Offer to import a device profile, then go on to add the device.

        A profile has to be in place before the device it describes is added,
        and this is the only entry point before any device exists. Skippable,
        since the built-in profiles cover the standard device types; asked
        anyway so the mechanism is visible.
        """
        errors: dict[str, str] = {}
        # Fills in whichever error is shown, so it is empty until there is one.
        # The step's own description interpolates nothing.
        placeholders: dict[str, str] = {}

        if user_input is not None:
            # A new submission either imports a new file or none; what an
            # earlier pass through this step imported is not reported again.
            self._imported = ""
            if not (file_id := user_input.get(FIELD_PROFILE_FILE)):
                return await self.async_step_profile_vendor()
            try:
                path = await self._async_store_profile(
                    file_id, user_input.get(FIELD_OVERWRITE, False)
                )
            except HomeAssistantError as err:
                # Every reason to get here is one the user can act on.
                errors["base"], placeholders = self._import_error(err)
            else:
                # A new file is a product to offer, not a change to any
                # binding; the vendor step reads the directory again and
                # lists it.
                self._imported = path.name
                return await self.async_step_profile_vendor()

        return self.async_show_form(
            step_id=STEP_USER,
            data_schema=PROFILE_IMPORT_SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
            last_step=False,
        )

    @override
    async def async_step_profile_vendor(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask whose product the device is; its products are the next step.

        Asked before the device is reached. The form offers to go back to the
        import step.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[FIELD_ACTION] == NAV_ACTION_BACK:
                return await self.async_step_user()
            error = await self._async_choose_vendor(user_input.get(FIELD_VENDOR))
            if error is None:
                return await self.async_step_profile_select()
            errors["base"] = error

        return await self._async_show_vendor_select(
            STEP_PROFILE_VENDOR,
            errors=errors,
            result=await self._async_imported(),
            back=True,
        )

    @override
    async def async_step_profile_select(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Ask which of the vendor's products the device is.

        The form offers to go back to the vendors.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[FIELD_ACTION] == NAV_ACTION_BACK:
                return await self.async_step_profile_vendor()
            error = await self._async_choose_profile(user_input.get(FIELD_PROFILE))
            if error is None:
                if self._pending_entry is None:
                    return await self._async_step_local_discovery()
                return await self._async_summary()
            errors["base"] = error

        return await self._async_show_profile_select(STEP_PROFILE_SELECT, errors=errors)
