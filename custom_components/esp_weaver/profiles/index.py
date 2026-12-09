# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""What the repository's ``index.json`` says about its files, computed from them.

The profile repository (``espressif/esp-weaver-profiles``) is
``vendors/<vendor>/<group>/<product>.yaml``, the group being the RainMaker SDK
the file is for (``classic``, ``neo``), and nothing else the integration
reads. Every product file is in one of the two; none sits directly under its
vendor.
``tools/build_profile_index.py`` runs this over the files on disk and writes
the result: the published index on ``master``, and an index per pull request
that the repository's CI publishes for the integration to read before the
merge (``github.py``). Both are read back here, so what the tool wrote is
what the integration lists.

This module and what it imports (``schema``, ``product``) stay clear of Home
Assistant, so the tool runs where only PyYAML and voluptuous are installed:
the profile repository's CI, a vendor's machine.
"""

from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import PurePosixPath
import re
from typing import Any, Final

import voluptuous as vol

from .product import (
    CATEGORY_UNKNOWN,
    GROUP_NEO,
    PROFILE_GROUPS,
    SOURCE_REPO,
    ProductCandidate,
    product_id,
)
from .schema import HASH_LENGTH, SLUG, YAML_SUFFIXES, ProfileError, parse_profile

VENDORS_DIR: Final = "vendors"
# How a product file's place in the repository is spelled in a refusal.
PROFILE_PATH_SHAPE: Final = (
    f"{VENDORS_DIR}/<vendor>/<group>/<product>.yaml, <group> being one of "
    f"{', '.join(sorted(PROFILE_GROUPS))}"
)
INDEX_FILE: Final = "index.json"
INDEX_VERSION: Final = 1

GITHUB_RAW: Final = "https://raw.githubusercontent.com"
# An index lists every product in the repository in a few hundred bytes each;
# it has no business being larger.
MAX_INDEX_SIZE: Final = 2 * 1024 * 1024

# What ESP RainMaker Neo's SDK accepts as the id of a device, a service or a
# parameter: 15 bytes at most, the length of the NVS key it is kept under, and
# no ".", which separates the ids in a path. The classic SDK has neither limit.
NEO_ID_MAX_BYTES: Final = 15
NEO_ID_SEPARATOR: Final = "."

_REPO: Final = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9_.-]+")
_SHA: Final = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True, slots=True)
class IndexSource:
    """The pull request an index was built from: which, of what, at which commit.

    The published index has none; an index CI builds for a pull request says
    so, and where its files are: ``repo`` is the fork the pull request was
    opened from, ``commit`` its head when the index was built.
    """

    pull: int
    repo: str
    commit: str

    @property
    def raw_base(self) -> str:
        """Return where the indexed files are read from, by commit.

        Files by commit never change, so a product downloaded later is the
        one the index hashed, however the pull request has moved since.
        """
        return f"{GITHUB_RAW}/{self.repo}/{self.commit}/"

    def as_document(self) -> dict[str, Any]:
        """Return the source as it is written into the index."""
        return {"pull": self.pull, "repo": self.repo, "commit": self.commit}


@dataclass(frozen=True, slots=True)
class ParsedIndex:
    """An index read back: its products, and what it says about itself."""

    products: list[ProductCandidate]
    source: IndexSource | None
    # CI's refusal of the pull request's files, in place of products.
    error: str | None


INDEX_ENTRY_SCHEMA: Final = vol.Schema(
    {
        vol.Required("vendor"): SLUG,
        vol.Required("product"): SLUG,
        vol.Required("path"): vol.All(str, vol.Length(min=1)),
        vol.Required("hash"): vol.All(
            str, vol.Length(min=HASH_LENGTH, max=HASH_LENGTH)
        ),
        vol.Optional("product_label"): str,
        vol.Optional("product_labels"): {str: str},
        vol.Optional("vendor_label"): str,
        vol.Optional("vendor_labels"): {str: str},
        vol.Optional("model"): str,
        vol.Optional("category"): str,
    },
    extra=vol.ALLOW_EXTRA,
)
INDEX_SOURCE_SCHEMA: Final = vol.Schema(
    {
        vol.Required("pull"): vol.All(int, vol.Range(min=1)),
        vol.Required("repo"): vol.Match(_REPO),
        vol.Required("commit"): vol.Match(_SHA),
    },
    extra=vol.ALLOW_EXTRA,
)
INDEX_SCHEMA: Final = vol.Schema(
    {
        vol.Required("version"): vol.In({INDEX_VERSION}),
        vol.Required("products"): [INDEX_ENTRY_SCHEMA],
        vol.Optional("source"): INDEX_SOURCE_SCHEMA,
        vol.Optional("error"): str,
    },
    extra=vol.ALLOW_EXTRA,
)


def is_profile_path(path: str) -> bool:
    """Say whether a path, relative to the repository root, is a product file.

    ``vendors/<vendor>/<group>/<product>.yaml``, the group being one of
    ``PROFILE_GROUPS``, and not a dotfile. A file directly under its vendor is
    not one: every product file says which SDK's devices it is for.
    """
    parts = PurePosixPath(path).parts
    return (
        len(parts) == 4
        and parts[0] == VENDORS_DIR
        and not parts[1].startswith(".")
        and parts[2] in PROFILE_GROUPS
        and not parts[3].startswith(".")
        and PurePosixPath(parts[3]).suffix in YAML_SUFFIXES
    )


def _shown(text: str) -> str:
    """Return the text as a browser shows it: trimmed, runs of blanks as one."""
    return " ".join(text.split())


def _check_edges(path: str, key: str, value: str) -> None:
    """Reject a ``label`` or ``model`` with blanks at either end.

    Invisible in the file and in the list, but ``model`` is compared with the
    firmware's byte for byte, so ``"A2 "`` fits no device and says nothing.
    """
    if value != value.strip():
        raise ProfileError(f"{path}: {key} {value!r} starts or ends with whitespace")


def neo_id_problem(name: str) -> str | None:
    """Say why Neo firmware cannot report a device or parameter under ``name``, or None."""
    if NEO_ID_SEPARATOR in name:
        return f"contains {NEO_ID_SEPARATOR!r}"
    if (length := len(name.encode("utf-8"))) > NEO_ID_MAX_BYTES:
        return f"is {length} bytes long, over the {NEO_ID_MAX_BYTES} an id may have"
    return None


def _check_neo_ids(path: str, content: dict[str, Any]) -> None:
    """Reject a file for Neo firmware that names what Neo firmware cannot report.

    Neo's SDK refuses to create a device, service or parameter under such an
    id, so the entity that names it would be created on no device at all.
    """
    blocks = [*(content.get("devices") or []), *(content.get("services") or [])]
    for block in blocks:
        if (name := block.get("name")) and (problem := neo_id_problem(name)):
            raise ProfileError(
                f"{path}: {block['type']} is narrowed to the name {name!r}, "
                f"which {problem} on ESP RainMaker Neo"
            )
        for entity in block.get("entities") or []:
            attributes = {
                **(entity.get("attributes") or {}),
                **(entity.get("extra_attributes") or {}),
            }
            for attribute in attributes.values():
                if problem := neo_id_problem(attribute["param"]):
                    raise ProfileError(
                        f"{path}: {entity['name']!r} reads the parameter "
                        f"{attribute['param']!r}, which {problem} on ESP RainMaker Neo"
                    )


def index_products(files: Iterable[tuple[str, str]]) -> list[ProductCandidate]:
    """Return one candidate per file, in path order, each with its content.

    Args:
        files: Each file's path relative to the repository root, posix style,
            and its text.

    Raises:
        ProfileError: A path is not
            ``vendors/<vendor>/<group>/<product>.yaml``; a file does not
            validate; its ``vendor``/``product`` disagree with the vendor
            directory and the file name; its ``label`` or ``model`` has
            whitespace at an end; a file under ``neo/`` names a device or a
            parameter by an id Neo firmware cannot have; two files in one
            place describe the same
            product; or two of one vendor's products show the same name. A
            product's files for the two SDKs are one product and may share
            a name.
    """
    products: list[ProductCandidate] = []
    # Which product each name a vendor's list would show stands for, and the
    # file that said so, to name both files when another product shows it.
    shown: dict[tuple[str, str], tuple[str, str]] = {}
    # The file each product has in each group, to name both when there are two.
    filed: dict[tuple[str, str], str] = {}
    for path, text in sorted(files):
        if not is_profile_path(path):
            raise ProfileError(f"{path}: expected {PROFILE_PATH_SHAPE}")
        parts = PurePosixPath(path)
        vendor, product = parts.parts[1], parts.stem

        parsed = parse_profile(text, path)
        candidate = ProductCandidate.from_parsed(
            parsed, source=SOURCE_REPO, location=path
        )
        if (candidate.vendor, candidate.product) != (vendor, product):
            raise ProfileError(
                f"{path}: declares {candidate.id} but sits under {vendor}/{product}"
            )
        _check_edges(path, "product_label", candidate.label)
        for language, label in candidate.labels.items():
            _check_edges(path, f"product_labels.{language}", label)
        _check_edges(path, "vendor_label", candidate.vendor_label)
        for language, label in candidate.vendor_labels.items():
            _check_edges(path, f"vendor_labels.{language}", label)
        _check_edges(path, "model", candidate.model)
        if candidate.group == GROUP_NEO:
            _check_neo_ids(path, parsed.validated)
        place = (candidate.id, candidate.group)
        if (other := filed.get(place)) is not None:
            raise ProfileError(
                f"{path} and {other} are both {candidate.id}; a product has one "
                "file in a directory"
            )
        filed[place] = path
        name = (vendor, _shown(candidate.name))
        if (named := shown.get(name)) is not None and named[0] != candidate.id:
            raise ProfileError(
                f"{path} and {named[1]} both show as {name[1]!r} in {vendor}'s "
                "list; change the label or model of one"
            )
        shown.setdefault(name, (candidate.id, path))
        products.append(candidate)

    return products


def index_document(
    products: Iterable[ProductCandidate],
    *,
    source: IndexSource | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Return the index as a document: what the integration downloads.

    An index built for a pull request names its ``source``; one whose files
    were refused carries the refusal as ``error`` in place of products, so
    that the integration can say why the pull request lists nothing.
    """
    document: dict[str, Any] = {"version": INDEX_VERSION}
    if source is not None:
        document["source"] = source.as_document()
    if error is not None:
        document["error"] = error
    document["products"] = [
        {
            "vendor": candidate.vendor,
            "product": candidate.product,
            "product_label": candidate.label,
            **({"product_labels": candidate.labels} if candidate.labels else {}),
            **(
                {"vendor_label": candidate.vendor_label}
                if candidate.vendor_label != candidate.vendor
                else {}
            ),
            **(
                {"vendor_labels": candidate.vendor_labels}
                if candidate.vendor_labels
                else {}
            ),
            "model": candidate.model,
            "category": candidate.category,
            "path": candidate.location,
            "hash": candidate.hash,
        }
        for candidate in products
    ]
    return document


def render_index(document: dict[str, Any]) -> str:
    """Return the index as it is written: stable, diff-friendly JSON."""
    return json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def parse_index(text: str, base: str | None) -> ParsedIndex:
    """Read an index back into candidates that know where their file is.

    Args:
        text: The index document.
        base: Where the files are, for an index that does not say - the
            published index, read from one of ``PROFILE_SOURCES``. An index
            with a ``source`` locates its files by that commit instead.

    Raises:
        ProfileError: The document is not an index this version reads, or
            says nothing about where its files are.
    """
    try:
        index = INDEX_SCHEMA(json.loads(text))
    except (json.JSONDecodeError, vol.Invalid) as err:
        raise ProfileError(f"is not usable as an index: {err}") from err

    source = None
    if (said := index.get("source")) is not None:
        source = IndexSource(said["pull"], said["repo"], said["commit"])
        base = source.raw_base
    if base is None:
        raise ProfileError("index does not say where its files are")

    candidates: list[ProductCandidate] = []
    for entry in index["products"]:
        path = entry["path"].lstrip("/")
        candidates.append(
            ProductCandidate(
                vendor=entry["vendor"],
                product=entry["product"],
                label=entry.get("product_label")
                or product_id(entry["vendor"], entry["product"]),
                labels=dict(entry.get("product_labels") or {}),
                vendor_label=entry.get("vendor_label") or entry["vendor"],
                vendor_labels=dict(entry.get("vendor_labels") or {}),
                model=entry.get("model", ""),
                source=SOURCE_REPO,
                hash=entry["hash"],
                location=path,
                url=base + path,
                category=entry.get("category", CATEGORY_UNKNOWN),
            )
        )
    return ParsedIndex(candidates, source, index.get("error"))
