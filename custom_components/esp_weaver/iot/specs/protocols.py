# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""The local control protocols a device may speak, and how each is told apart.

RainMaker (``classic``) serves ESP-IDF's ``esp_local_ctrl``: two properties
behind one ``control`` endpoint. RainMaker Neo (``neo``) serves ``get_config``,
``get_params`` and ``set_params`` on the same transport and security.

A device says which it is by the mDNS service it advertises. A config entry
stores the ``key``; an entry without one is classic.
"""

from dataclasses import dataclass
from typing import Final

_MDNS_SUFFIX: Final[str] = "._tcp.local."


@dataclass(frozen=True, slots=True)
class LocalProtocol:
    """One local control protocol: where it is advertised and where it answers."""

    key: str
    # The mDNS service name, without the ``._tcp.local.`` every one ends in.
    service_type: str
    # Unencrypted; says which security the device runs before any session.
    version_endpoint: str
    # Where the protocomm handshake is carried out.
    session_endpoint: str
    # The block of the version document that describes this protocol.
    version_key: str

    @property
    def mdns_type(self) -> str:
        """The service type as zeroconf is asked for it."""
        return f"{self.service_type}{_MDNS_SUFFIX}"


PROTOCOL_CLASSIC: Final = LocalProtocol(
    key="classic",
    service_type="_esp_local_ctrl",
    version_endpoint="esp_local_ctrl/version",
    session_endpoint="esp_local_ctrl/session",
    version_key="local_ctrl",
)

PROTOCOL_NEO: Final = LocalProtocol(
    key="neo",
    service_type="_esp_rmaker_ctrl",
    version_endpoint="rmaker_local_ctrl/version",
    session_endpoint="rmaker_local_ctrl/session",
    version_key="rmaker_local_ctrl",
)

LOCAL_PROTOCOLS: Final[tuple[LocalProtocol, ...]] = (PROTOCOL_CLASSIC, PROTOCOL_NEO)

# What a Neo node lists in its ``cap`` TXT record when its params can be read
# and written. A node may advertise the service for challenge-response alone.
NEO_CAPABILITY_LOCAL_CTRL: Final[str] = "local_ctrl"


def protocol_for_key(key: str | None) -> LocalProtocol:
    """Return the protocol a stored key names; unknown or missing is classic."""
    return next((p for p in LOCAL_PROTOCOLS if p.key == key), PROTOCOL_CLASSIC)


def protocol_for_service(mdns_type: str) -> LocalProtocol | None:
    """Return the protocol advertised under an mDNS service type, if it is one.

    mDNS names are compared without regard to case.
    """
    wanted = mdns_type.lower()
    return next((p for p in LOCAL_PROTOCOLS if p.mdns_type == wanted), None)
