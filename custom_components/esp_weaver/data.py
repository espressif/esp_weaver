# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""What the integration keeps: in ``hass.data``, as one typed object, and in an entry."""

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, TypedDict

from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

if TYPE_CHECKING:
    from aioespweaver import ESPWeaverApi
    from aioespweaver.profiles import RegistryCache

    from .profiles.catalog import ProfileCatalog
    from .profiles.selection import ProfileStore


class ESPConfigEntryData(TypedDict, total=False):
    """What one device's config entry stores."""

    host: str
    port: int
    node_id: str
    # Proof of Possession, used by security versions 1 and 2.
    custom_pop: str
    # 0 for none, 1 for PoP, 2 for SRP6a.
    security_version: int
    # Whether the mDNS record carried the device's identity.
    identity_advertised: bool
    # The local control protocol the device speaks. Absent means
    # classic, which is what every entry made before Neo was supported is.
    protocol: Literal["classic", "neo"]


@dataclass
class DomainData:
    """What the integration holds for the lifetime of a run.

    The device API and the profile caches are shared by every entry, read on
    first use, and dropped once no entry owns the API anymore.
    """

    api: ESPWeaverApi | None = None
    api_owners: set[str] = field(default_factory=set)
    # The profile binding each loaded entry was set up with, so that an
    # options change can tell whether it was the binding that changed.
    loaded_bindings: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    catalog: ProfileCatalog | None = None
    catalog_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    store: ProfileStore | None = None
    # The registries already built, over the library's service layer.
    registries: RegistryCache | None = None
    registries_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


DATA_KEY: HassKey[DomainData] = HassKey(DOMAIN)


@callback
def domain_data(hass: HomeAssistant) -> DomainData:
    """Return the integration's data, creating it on first use."""
    data = hass.data.get(DATA_KEY)
    if data is None:
        data = hass.data[DATA_KEY] = DomainData()
    return data


@callback
def drop_domain_data(hass: HomeAssistant) -> None:
    """Forget everything kept for this run."""
    hass.data.pop(DATA_KEY, None)
