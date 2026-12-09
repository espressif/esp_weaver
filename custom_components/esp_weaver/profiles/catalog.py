# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Everything a device could be bound to, gathered into one list.

Shipped products, the configuration directory, copies kept from earlier
bindings, and the local copy of the repository - refreshed first when asked to
go online. Everything found is listed; nothing here prefers one copy over
another or preselects anything.
"""

from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Any, cast

from homeassistant.core import HomeAssistant

from ..data import domain_data
from .loader import CUSTOM_PROFILE_DIR, scan_builtin, scan_local, sync_file_issues
from .mirror import CatalogError, async_get_mirror
from .product import (
    SOURCE_BUILTIN,
    SOURCE_CACHED,
    SOURCE_LOCAL,
    SOURCE_REPO,
    ProductCandidate,
    ProfileProblem,
)
from .store import async_get_store

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProductLine:
    """One line of the product list: a product, in each edition it comes in.

    A vendor files a product once per RainMaker SDK (``classic/fan.yaml``,
    ``neo/fan.yaml``) under one id. A file in the configuration folder may
    also be in neither directory, for either SDK, and so may a kept copy
    (``ProductCandidate.kept_group``). The list shows one line,
    and the SDK of the device picked says which edition is bound.
    """

    editions: tuple[ProductCandidate, ...]

    @property
    def head(self) -> ProductCandidate:
        """Return the edition the line is named and keyed by."""
        return self.editions[0]

    @property
    def key(self) -> str:
        """Return what tells this line apart from every other in the list."""
        return self.head.key

    def holds(self, key: str) -> bool:
        """Say whether the candidate offered under ``key`` is one of the editions."""
        return any(edition.key == key for edition in self.editions)

    def for_sdk(self, sdk: str | None) -> ProductCandidate | None:
        """Return the edition for devices built on ``sdk``, or None for none.

        The one in that SDK's directory, else the one in neither directory:
        a file in the configuration folder, or a kept copy that is for
        either SDK. An unknown SDK is answered with the head.
        """
        if sdk is None:
            return self.head
        for wanted in (sdk, ""):
            for edition in self.editions:
                if edition.group == wanted:
                    return edition
        return None


def _same_copy(one: ProductCandidate, other: ProductCandidate) -> bool:
    """Say whether two candidates are one edition of a product, found twice.

    Same name, same content hash, and not filed for different SDKs.
    """
    return (one.id, one.hash, one.name) == (other.id, other.hash, other.name) and (
        one.group == other.group or not one.group or not other.group
    )


def _folded(
    line: list[ProductCandidate], other: list[ProductCandidate]
) -> list[ProductCandidate] | None:
    """Return ``line`` with what ``other`` adds, or None if they are not copies.

    Copies share an edition and disagree on none.
    """
    added: list[ProductCandidate] = []
    shared = False
    for edition in other:
        if any(_same_copy(edition, held) for held in line):
            shared = True
        elif any(held.group == edition.group for held in line):
            return None
        else:
            added.append(edition)
    return [*line, *added] if shared else None


@dataclass(frozen=True, slots=True)
class ProfileCatalog:
    """What can be offered right now, keyed per copy, and what went wrong."""

    candidates: dict[str, ProductCandidate]
    problems: list[ProfileProblem] = field(default_factory=list)
    # Why the last refresh of the repository copy this run fell short. Empty
    # when it was never asked, or when the copy holds everything listed.
    index_error: str = ""
    # Whether the repository copy was refreshed for this build.
    online: bool = False
    # When the repository copy was last brought up to the index, if ever.
    repository_synced_at: str | None = None
    # The pull request the copy follows instead of the published index, as
    # typed, and the commit it was last read at; None when it follows the
    # index.
    repository_source: str | None = None
    repository_commit: str | None = None

    def get(self, key: str) -> ProductCandidate | None:
        """Return the candidate offered under this key, if any."""
        return self.candidates.get(key)

    def repository(self) -> list[ProductCandidate]:
        """Return what the repository copy holds."""
        return [c for c in self.candidates.values() if c.source == SOURCE_REPO]

    def by_id(self, wanted: str) -> list[ProductCandidate]:
        """Return every copy of the product with this id, in list order."""
        return [c for c in self.sorted() if c.id == wanted]

    def editions(self, wanted: str, source: str, sdk: str) -> list[ProductCandidate]:
        """Return this product's copies from this source for devices built on ``sdk``.

        Those in that SDK's directory, else those in neither directory.
        """
        copies = [c for c in self.by_id(wanted) if c.source == source]
        return [c for c in copies if c.group == sdk] or [
            c for c in copies if not c.group
        ]

    def by_hash(
        self, content_hash: str, product: str, source: str
    ) -> ProductCandidate | None:
        """Return this product's copy with this content from this source, if offered."""
        return next(
            (
                c
                for c in self.sorted()
                if c.hash == content_hash and c.id == product and c.source == source
            ),
            None,
        )

    def vendors(self, sdk: str | None = None) -> dict[str, int]:
        """Return every vendor with a line, and how many, in list order.

        With ``sdk``, only the lines that have an edition for it count.
        """
        counts: dict[str, int] = {}
        for line in self.lines(sdk=sdk):
            vendor = line.head.vendor
            counts[vendor] = counts.get(vendor, 0) + 1
        return dict(sorted(counts.items()))

    def lines(
        self, vendor: str | None = None, sdk: str | None = None
    ) -> list[ProductLine]:
        """Return the lines of the product list: one per product, not per file.

        With ``vendor``, only that vendor's; with ``sdk``, only the lines that
        have an edition for it.
        """
        return [line for line in self._lines(vendor) if line.for_sdk(sdk) is not None]

    def line_of(self, key: str) -> ProductLine | None:
        """Return the line the candidate offered under ``key`` is picked as.

        A candidate on no line is a copy of an edition another line shows, and
        is picked with the editions found beside it.
        """
        if (candidate := self.get(key)) is None:
            return None
        for lines in (self._lines(candidate.vendor), self._placed(candidate.vendor)):
            for line in lines:
                if line.holds(key):
                    return line
        return None

    def _placed(self, vendor: str | None) -> list[ProductLine]:
        """Return the lines as each place holds them, before copies are folded.

        Candidates of one id from one place are a product's editions; two in
        the same directory are two products, each a line.
        """
        placed: list[list[ProductCandidate]] = []
        for candidate in self.sorted(vendor):
            home = next(
                (
                    editions
                    for editions in placed
                    if (editions[0].id, editions[0].source)
                    == (candidate.id, candidate.source)
                    and all(held.group != candidate.group for held in editions)
                ),
                None,
            )
            # A kept copy is a file of its own, whatever else was kept.
            if home is None or candidate.source == SOURCE_CACHED:
                placed.append([candidate])
            else:
                home.append(candidate)
        return [ProductLine(tuple(editions)) for editions in placed]

    def _lines(self, vendor: str | None) -> list[ProductLine]:
        """Return every line of the product list, whatever SDK it is for.

        Lines whose editions are the same files found in two places are one
        line: the first in list order (the user's folder, built-in, the kept
        copy, the repository), with the editions only the others hold. Lines
        that differ in an edition stay apart.
        """
        kept: list[list[ProductCandidate]] = []
        for line in self._placed(vendor):
            editions = list(line.editions)
            for index, held in enumerate(kept):
                if (folded := _folded(held, editions)) is not None:
                    kept[index] = folded
                    break
            else:
                kept.append(editions)
        return [ProductLine(tuple(editions)) for editions in kept]

    def sorted(self, vendor: str | None = None) -> list[ProductCandidate]:
        """Return the candidates by vendor, category, product, source, location.

        With ``vendor``, only that vendor's.
        """
        return sorted(
            (
                c
                for c in self.candidates.values()
                if vendor is None or c.vendor == vendor
            ),
            key=lambda c: (c.vendor, c.category_rank, c.product, c.rank, c.location),
        )

    def describe(self) -> dict[str, Any]:
        """Return a diagnostics-friendly summary."""
        return {
            "online": self.online,
            "index_error": self.index_error,
            "repository_synced_at": self.repository_synced_at,
            "products": [c.describe() for c in self.sorted()],
            "problems": [
                {"kind": p.kind, "file": str(p.path), "detail": p.detail}
                for p in self.problems
            ],
        }


def _scan_disk(custom_dir: Path) -> tuple[list[ProductCandidate], list[ProfileProblem]]:
    """Read both directories. Blocking."""
    builtin, problems = scan_builtin(SOURCE_BUILTIN)
    local, local_problems = scan_local(custom_dir, SOURCE_LOCAL)
    return [*builtin, *local], [*problems, *local_problems]


async def async_build_catalog(hass: HomeAssistant, *, online: bool) -> ProfileCatalog:
    """Assemble the list from disk, the store and the repository copy.

    With ``online``, the repository copy's index is refreshed first - the
    list then shows the repository as it is, or as it was last seen when the
    repository does not answer. A product's file is downloaded when it is
    picked; see ``async_fetch_content``. The disk scan also refreshes the
    repairs about unreadable files.
    """
    custom_dir = Path(hass.config.path(CUSTOM_PROFILE_DIR))
    on_disk, problems = await hass.async_add_executor_job(_scan_disk, custom_dir)
    store = await async_get_store(hass)
    mirror = await async_get_mirror(hass)
    if online:
        await mirror.async_sync(hass)

    found = [*on_disk, *store.candidates(), *mirror.candidates()]
    candidates = {candidate.key: candidate for candidate in found}

    sync_file_issues(hass, problems)
    catalog = ProfileCatalog(
        candidates=candidates,
        problems=problems,
        index_error=mirror.sync_error,
        online=online,
        repository_synced_at=mirror.synced_at,
        repository_source=mirror.source,
        repository_commit=mirror.source_commit,
    )
    domain_data(hass).catalog = catalog
    _LOGGER.debug(
        "Profile catalog holds %d products (%d from the repository copy%s)",
        len(candidates),
        len(catalog.repository()),
        ", just refreshed" if online and not mirror.sync_error else "",
    )
    return catalog


async def async_get_catalog(hass: HomeAssistant) -> ProfileCatalog:
    """Return the offline catalog, building it on first use, under a lock."""
    data = domain_data(hass)
    if data.catalog is not None:
        return data.catalog

    async with data.catalog_lock:
        # Whoever held the lock before us may have built it meanwhile; the
        # type checker cannot see the await inside the lock, hence the cast.
        if (built := cast(ProfileCatalog | None, data.catalog)) is not None:
            return built
        return await async_build_catalog(hass, online=False)


async def async_refresh_catalog(hass: HomeAssistant, *, online: bool) -> ProfileCatalog:
    """Read everything again, refreshing the repository copy first if asked."""
    async with domain_data(hass).catalog_lock:
        return await async_build_catalog(hass, online=online)


async def async_fetch_content(
    hass: HomeAssistant, candidate: ProductCandidate
) -> ProductCandidate:
    """Return the candidate with its content in hand, downloading if it has none.

    A repository product is fetched when the copy does not hold it at the
    hash the index promises, and kept, so the next pick of it is offline.

    Raises:
        CatalogError: The product could not be fetched or is not a profile.
    """
    if candidate.source == SOURCE_REPO:
        mirror = await async_get_mirror(hass)
        return await mirror.async_fetch(hass, candidate)
    # Every other source is read from a file or the store, content and all.
    if candidate.content is None:
        raise CatalogError(f"{candidate.id} from {candidate.source} has no content")
    return candidate
