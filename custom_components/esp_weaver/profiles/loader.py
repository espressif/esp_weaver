# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Says where product profiles are read from: the ones shipped, and the vendor's own.

The ``esp-weaver-profiles`` package holds the built-in products, and
``aioespweaver`` the service layer; vendors' own go anywhere under
``<config>/esp_weaver/``. Reading the files is the library's
(``aioespweaver.profiles.loader``).
"""

import logging
from pathlib import Path
from typing import Final

from aioespweaver.profiles.loader import load_service_layer, scan_directory
from aioespweaver.profiles.product import (
    SOURCE_BUILTIN,
    ProductCandidate,
    ProfileProblem,
)
from aioespweaver.profiles.registry import ProfileRegistry
from aioespweaver.profiles.schema import ProfileError, profile_blocks
import esp_weaver_profiles

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from ..const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# The built-in products, one directory per vendor.
PROFILE_DIR: Final[Path] = esp_weaver_profiles.VENDORS_DIR

# The vendor whose reference products ship with the integration.
BUILTIN_VENDOR: Final[str] = "espressif"

# The directory under the configuration folder that holds the vendor's own.
CUSTOM_PROFILE_DIR: Final[str] = DOMAIN

# Prefix of every repair about a profile file, so a load can clear its own.
ISSUE_PREFIX: Final[str] = "profile_file_"


def scan_builtin(source: str) -> tuple[list[ProductCandidate], list[ProfileProblem]]:
    """Read the built-in products shipped in ``esp-weaver-profiles``. Blocking."""
    return scan_directory(PROFILE_DIR, source)


def builtin_registry(product: str) -> ProfileRegistry:
    """Return the registry for a shipped product. Blocking; for tooling and tests.

    Raises:
        ProfileError: The product is not among the shipped ones.
    """
    products, _ = scan_builtin(SOURCE_BUILTIN)
    for candidate in products:
        if candidate.id == product and candidate.content is not None:
            devices, services = profile_blocks(candidate.content, candidate.id)
            return ProfileRegistry.for_product(
                candidate.id, devices, services, load_service_layer()
            )
    raise ProfileError(f"No shipped product {product!r} in {PROFILE_DIR}")


def _prepare_custom_dir(custom_dir: Path) -> None:
    """Create the vendor profile directory if it is not there yet. Blocking."""
    try:
        custom_dir.mkdir(exist_ok=True)
    except OSError as err:
        # A read-only config directory is unusual but not our business to fix.
        _LOGGER.debug("Could not create %s: %s", custom_dir, err)


def scan_local(
    custom_dir: Path, source: str
) -> tuple[list[ProductCandidate], list[ProfileProblem]]:
    """Read the vendor's own products from the configuration directory. Blocking."""
    _prepare_custom_dir(custom_dir)
    return scan_directory(custom_dir, source)


@callback
def sync_file_issues(hass: HomeAssistant, problems: list[ProfileProblem]) -> None:
    """Mirror the load problems into repairs, dropping ones now fixed."""
    wanted = {
        f"{ISSUE_PREFIX}{problem.kind}_{problem.issue_name}": problem
        for problem in problems
    }

    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith(ISSUE_PREFIX):
            if issue_id not in wanted:
                ir.async_delete_issue(hass, DOMAIN, issue_id)

    for issue_id, problem in wanted.items():
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=f"profile_{problem.kind}",
            translation_placeholders={
                "filename": problem.filename,
                "directory": str(problem.path.parent),
                "detail": problem.detail,
            },
        )
