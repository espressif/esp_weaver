# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""From a device in hand to a config entry bound to a product."""

from abc import abstractmethod
from typing import Any, override

from aioespweaver.parsers.property_parser import node_name

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from ..const import CONF_NODE_ID, DOMAIN
from ..data import ESPConfigEntryData
from ..profiles import async_keep, options_with_binding
from .const import MESSAGE_OTHER_DEVICE
from .profile_choice import ProfileChoiceMixin


class BindingSteps(ProfileChoiceMixin, ConfigFlow):
    """The steps from a device in hand to an entry bound to a product.

    A base the step groups build on, not a flow of its own.
    """

    def __init__(self) -> None:
        """Start with nothing chosen and no entry to create."""
        super().__init__()
        # What binding creates; set by the local steps once the device has
        # been read.
        self._pending_entry: tuple[str, ESPConfigEntryData] | None = None

    def _get_existing_node_ids(self) -> set[str]:
        """Get set of already configured node IDs."""
        return {
            entry.data[CONF_NODE_ID]
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        }

    @override
    async def _async_summary(self) -> ConfigFlowResult:
        """Rehearse the product against the device in hand, then create the entry."""
        # Set by the steps that lead here; the flow offers no way around them.
        assert self._pending_entry is not None
        return await super()._async_summary()

    @override
    async def _async_back_to_vendors(self) -> ConfigFlowResult:
        """Return to the vendor step, keeping the device that was reached."""
        return await self.async_step_profile_vendor()

    @abstractmethod
    async def async_step_profile_vendor(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The vendor step, provided by the flow class."""

    @abstractmethod
    async def async_step_profile_select(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The product step, provided by the flow class; the device list goes back to it."""

    @override
    async def _async_confirm(self) -> ConfigFlowResult:
        """Create the entry, bound to the product that was chosen for it."""
        assert self._pending_entry is not None
        assert self._chosen is not None
        binding = await async_keep(self.hass, self._chosen)

        advertised, config_data = self._pending_entry
        return self.async_create_entry(
            title=await self._async_pending_title(advertised),
            data=config_data,
            options=options_with_binding(None, binding),
        )

    async def _async_pending_title(self, advertised: str) -> str:
        """Return the entry's title, worked out once the node has been read.

        The name the node gives; failing that, the one the device advertised
        before it was reached; failing both, the localized "Other device"
        fallback: not a vendor's name, since the products are many vendors',
        and not the node id, which means nothing to the user. Renamed on the
        device page.
        """
        return (
            node_name(self._node_config, self._node_params)
            or advertised
            or await self._async_message(MESSAGE_OTHER_DEVICE)
        )
