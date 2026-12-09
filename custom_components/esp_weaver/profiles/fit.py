# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Whether a product is for a device, judged from what the device says of itself.

The product is picked before the device, so the device list is narrowed to what
the product fits, and the check is repeated against the node config once the
device is read. Two things are held against the product: the SDK the device's
firmware is built on, and the model it reports.

SDK
    ESP RainMaker and ESP RainMaker Neo report a device differently, so a
    file under ``classic/`` or ``neo/`` is for devices of that SDK alone, and
    a file under neither is for either. A device says which SDK it is by the
    mDNS service it advertises. One edition is judged against one device.

``model``
    The device's model must be the one the product names, byte for byte - what
    tells a vendor's A1 from its A2. Espressif's per-type reference profiles
    name ``"*"``, so they fit a device whose firmware reports ``"*"`` as its
    model, and nothing else: a vendor's device is listed under the vendor's own
    product, never under a reference one.

Device types are not part of the identity. They are settled once the node is
read, entity by entity: a device type the node reports but the product does
not declare is listed as unknown, and a device type the product declares but
the node lacks builds nothing (see ``resolver``).

Before the handshake the model comes from the mDNS TXT record; after it, from
the node config. A device whose record carries no model (older firmware) is not
judged at all: such firmware reports its project name as the model, which says
nothing about the product it is.
"""

from typing import Any, Final

from .product import ProductCandidate

# Why a device is not the product's, for the flow to say.
MISFIT_MODEL: Final = "model"
MISFIT_SDK: Final = "sdk"


def reported_model(node_config: dict[str, Any]) -> str | None:
    """Return the model a node config reports, or None when it gives none."""
    info = node_config.get("info") or {}
    model = info.get("model") if isinstance(info, dict) else None
    return str(model) if model else None


def sdk_misfit(product: ProductCandidate, sdk: str | None) -> str | None:
    """Return ``MISFIT_SDK`` when the product is filed for another SDK, else None.

    ``sdk`` is ``classic`` or ``neo``; None, not known yet, rules nothing out.
    """
    if sdk is None or not product.group or product.group == sdk:
        return None
    return MISFIT_SDK


def misfit(product: ProductCandidate, model: str | None) -> str | None:
    """Return why the device is not the product's, or None when it is.

    ``MISFIT_MODEL`` when it reports another model than the product names, or
    none.
    """
    if model == product.model:
        return None
    return MISFIT_MODEL
