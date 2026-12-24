# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Which product each device is bound to, and the registry that follows from it.

The binding is a config entry option: product id, source, and the hash of the
content chosen. The store holds that content, so the device keeps resolving
against what the user confirmed whatever happens to the file. What a binding
and a kept record are is the library's (``aioespweaver.profiles.selection``,
``aioespweaver.profiles.kept``); here they meet the config entry and
``.storage``.
"""

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Final

from aioespweaver import PROTOCOL_CLASSIC, protocol_for_key
from aioespweaver.profiles import (
    KeptProfiles,
    ProductCandidate,
    ProfileBinding,
    ProfileRegistry,
    RegistryCache,
)

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..const import CONF_NODE_ID, CONF_PROTOCOL, DOMAIN
from ..data import domain_data

if TYPE_CHECKING:
    from ..coordinator import ESPConfigEntry
    from .catalog import ProfileCatalog

_LOGGER = logging.getLogger(__name__)

# The config entry option that holds the binding.
OPTION_PROFILE: Final = "profile"

STORAGE_KEY: Final = f"{DOMAIN}.profiles"
STORAGE_VERSION: Final = 1

# The update repair: one per product, source and SDK, for every device bound
# to it.
ISSUE_UPDATE_PREFIX: Final = "profile_update_"
# What the issue carries for its fix flow.
ISSUE_DATA_PRODUCT: Final = "product_id"
ISSUE_DATA_SOURCE: Final = "source"
ISSUE_DATA_HASH: Final = "hash"
ISSUE_DATA_SDK: Final = "sdk"


class ProfileMissingError(ConfigEntryError):
    """The content a device is bound to cannot be produced.

    A ConfigEntryError: the entry fails outright rather than resolving against
    some other file. The way out is to remove the device and add it again.
    """

    def __init__(self, entry: ESPConfigEntry, binding: ProfileBinding | None) -> None:
        """Describe the entry and what it was bound to, if anything."""
        if binding is None:
            key = "profile_unbound"
            placeholders = {"device": entry.title}
        else:
            key = "profile_missing"
            placeholders = {
                "device": entry.title,
                "product": binding.id,
                "hash": binding.hash,
            }
        super().__init__(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        )
        self.binding = binding


def binding_of(entry: ESPConfigEntry) -> ProfileBinding | None:
    """Read the binding off an entry, or None if it has no usable one."""
    return ProfileBinding.from_stored(entry.options.get(OPTION_PROFILE))


def options_with_binding(
    options: dict[str, Any] | None, binding: ProfileBinding
) -> dict[str, Any]:
    """Return the entry options with this binding in place of any earlier one."""
    return {**(options or {}), OPTION_PROFILE: binding.as_stored()}


class ProfileStore:
    """The profiles devices are bound to, persisted under ``.storage``."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Wrap Home Assistant's store without reading it yet."""
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._kept = KeptProfiles()
        self._loaded = False
        self._load_lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Read the store, once; a record today's schema refuses is not offered."""
        async with self._load_lock:
            if self._loaded:
                return
            self._kept.load(await self._store.async_load())
            self._loaded = True

    def get(self, product_id: str, content_hash: str) -> ProductCandidate | None:
        """Return the stored profile for this product and content, or None."""
        return self._kept.get(product_id, content_hash)

    def candidates(self) -> list[ProductCandidate]:
        """Return everything stored, each as a candidate a device could choose."""
        return self._kept.candidates()

    async def async_put(self, candidate: ProductCandidate) -> None:
        """Keep a candidate's content by product id and hash; existing keys stay."""
        if self._kept.put(candidate, dt_util.utcnow()):
            await self._store.async_save(self._kept.snapshot())

    async def async_prune(self, keep: set[tuple[str, str]]) -> None:
        """Drop every stored profile not among the ``(product id, hash)`` pairs given."""
        if self._kept.prune(keep, dt_util.utcnow()):
            await self._store.async_save(self._kept.snapshot())


async def async_get_store(hass: HomeAssistant) -> ProfileStore:
    """Return the shared store, reading it on first use."""
    data = domain_data(hass)
    if data.store is None:
        data.store = ProfileStore(hass)
    await data.store.async_load()
    return data.store


def entry_sdk(entry: ESPConfigEntry) -> str:
    """Return the RainMaker SDK an entry's device is built on: ``classic`` or ``neo``.

    An entry that stores none was made before Neo, and is classic.
    """
    return protocol_for_key(entry.data.get(CONF_PROTOCOL)).key


def update_issue_id(
    product_id: str, source: str, sdk: str = PROTOCOL_CLASSIC.key
) -> str:
    """Return the id of the repair offering this product's content from this source.

    The id for classic devices is the one every version has used.
    """
    issue_id = f"{ISSUE_UPDATE_PREFIX}{source}__{product_id.replace('/', '__')}"
    return issue_id if sdk == PROTOCOL_CLASSIC.key else f"{issue_id}__{sdk}"


def entries_to_update(
    hass: HomeAssistant, product_id: str, source: str, content_hash: str, sdk: str
) -> list[ESPConfigEntry]:
    """Return the entries bound to this product from this source and behind it.

    Only those whose device is built on ``sdk``.
    """
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if (binding := binding_of(entry)) is not None
        and binding.id == product_id
        and binding.source == source
        and binding.hash != content_hash
        and entry_sdk(entry) == sdk
    ]


async def async_registry_for_candidate(
    hass: HomeAssistant, candidate: ProductCandidate
) -> ProfileRegistry:
    """Return the registry a device bound to this candidate resolves against.

    Raises:
        ValueError: The candidate carries no content.
    """
    data = domain_data(hass)
    if (registries := data.registries) is None:
        async with data.registries_lock:
            if (registries := data.registries) is None:
                # Reads the service layer that ships with the library.
                registries = await hass.async_add_executor_job(RegistryCache.shipped)
                data.registries = registries
    return registries.for_candidate(candidate)


async def async_stored_product_for_entry(
    hass: HomeAssistant, entry: ESPConfigEntry
) -> ProductCandidate:
    """Return the product an entry is bound to, exactly as the store holds it.

    No other file is substituted; what the user confirmed is what runs.

    Raises:
        ProfileMissingError: The entry has no binding, or the store no longer
            holds the content it is bound to.
    """
    binding = binding_of(entry)
    if binding is None:
        _LOGGER.error(
            "Node %s was added before products were chosen per device and has "
            "no binding; remove it and add it again",
            entry.data.get(CONF_NODE_ID),
        )
        raise ProfileMissingError(entry, None)

    store = await async_get_store(hass)
    stored = store.get(binding.id, binding.hash)
    if stored is None:
        _LOGGER.error(
            "Node %s is bound to %s at %s, which is no longer stored; remove "
            "the device and add it again",
            entry.data.get(CONF_NODE_ID),
            binding.id,
            binding.hash,
        )
        raise ProfileMissingError(entry, binding)
    return stored


async def async_registry_for_entry(
    hass: HomeAssistant, entry: ESPConfigEntry
) -> ProfileRegistry:
    """Return the registry this entry's device resolves against.

    Raises:
        ProfileMissingError: The entry has no binding, or the store no longer
            holds the content it is bound to.
    """
    stored = await async_stored_product_for_entry(hass, entry)
    return await async_registry_for_candidate(hass, stored)


async def async_keep(
    hass: HomeAssistant, candidate: ProductCandidate
) -> ProfileBinding:
    """Keep a candidate's content and return the binding that names it.

    The store is always written before the binding exists.
    """
    store = await async_get_store(hass)
    await store.async_put(candidate)
    return ProfileBinding.for_candidate(candidate)


async def async_bind(
    hass: HomeAssistant, entry: ESPConfigEntry, candidate: ProductCandidate
) -> ProfileBinding:
    """Bind an entry to a candidate, keeping the content it was bound to."""
    binding = await async_keep(hass, candidate)
    hass.config_entries.async_update_entry(
        entry, options=options_with_binding(dict(entry.options), binding)
    )
    return binding


@callback
def async_sync_binding_issues(hass: HomeAssistant, catalog: ProfileCatalog) -> None:
    """Raise or withdraw the update repairs, against the current catalog.

    One repair per product whose current content differs from what its devices
    are bound to. Only the source a device was bound from is watched, and of
    that source's files for the product, the one for the SDK the device is
    built on. Nothing here changes a binding; the repair's fix flow does.
    """
    issues = ir.async_get(hass)

    outdated: dict[tuple[str, str, str], ProductCandidate] = {}
    for entry in hass.config_entries.async_entries(DOMAIN):
        binding = binding_of(entry)
        if binding is None:
            continue
        sdk = entry_sdk(entry)
        copies = catalog.editions(binding.id, binding.source, sdk)
        if copies and all(c.hash != binding.hash for c in copies):
            outdated[(binding.id, binding.source, sdk)] = copies[0]

    wanted = {
        update_issue_id(product_id, source, sdk): (candidate, sdk)
        for (product_id, source, sdk), candidate in outdated.items()
    }
    for domain, issue_id in list(issues.issues):
        if (
            domain == DOMAIN
            and issue_id.startswith(ISSUE_UPDATE_PREFIX)
            and issue_id not in wanted
        ):
            ir.async_delete_issue(hass, DOMAIN, issue_id)

    for issue_id, (candidate, sdk) in wanted.items():
        devices = entries_to_update(
            hass, candidate.id, candidate.source, candidate.hash, sdk
        )
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="profile_update",
            translation_placeholders={
                "product": candidate.id,
                "product_label": candidate.localized_label(hass.config.language),
                "source": candidate.source,
                "count": str(len(devices)),
                "devices": ", ".join(entry.title for entry in devices),
            },
            data={
                ISSUE_DATA_PRODUCT: candidate.id,
                ISSUE_DATA_SOURCE: candidate.source,
                ISSUE_DATA_HASH: candidate.hash,
                ISSUE_DATA_SDK: sdk,
            },
        )


async def async_prune_store(hass: HomeAssistant) -> None:
    """Drop stored content no entry is bound to."""
    keep = {
        (binding.id, binding.hash)
        for entry in hass.config_entries.async_entries(DOMAIN)
        if (binding := binding_of(entry)) is not None
    }
    store = await async_get_store(hass)
    await store.async_prune(keep)
