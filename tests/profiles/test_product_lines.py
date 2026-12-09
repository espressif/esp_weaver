# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test how the product list makes one line of a product's files.

A vendor files a product once per RainMaker SDK (``classic/fan.yaml``,
``neo/fan.yaml``). Only the user's folder can also hold a file in neither
directory, which is for either SDK. The list shows one line, and the SDK of
the device picked says which file it is bound to.
"""

import pytest

from custom_components.esp_weaver.iot.specs.protocols import (
    PROTOCOL_CLASSIC,
    PROTOCOL_NEO,
)
from custom_components.esp_weaver.profiles.catalog import ProductLine, ProfileCatalog
from custom_components.esp_weaver.profiles.loader import BUILTIN_VENDOR, scan_builtin
from custom_components.esp_weaver.profiles.product import (
    GROUP_CLASSIC,
    GROUP_NEO,
    SOURCE_BUILTIN,
    SOURCE_CACHED,
    SOURCE_LOCAL,
    SOURCE_REPO,
    ProductCandidate,
)

CLASSIC = PROTOCOL_CLASSIC.key
NEO = PROTOCOL_NEO.key

# Where each source keeps a vendor's files, up to the vendor.
_ROOT = {SOURCE_BUILTIN: "", SOURCE_REPO: "vendors/", SOURCE_LOCAL: ""}
# The directory of a vendor each file is in, by a name the tests read well.
_DIRECTORY = {GROUP_CLASSIC: "classic/", GROUP_NEO: "neo/", "": ""}


def _fan(
    group: str, source: str = SOURCE_BUILTIN, content: str | None = None
) -> ProductCandidate:
    """Return acme's fan as one source holds it in one directory.

    Each directory's file has content of its own unless ``content`` says
    otherwise, as files written for different SDKs do.
    """
    return ProductCandidate(
        "acme",
        "fan",
        "Fan",
        source,
        content or f"{group or 'either'}-1",
        location=f"{_ROOT[source]}acme/{_DIRECTORY[group]}fan.yaml",
        model="*",
    )


def _kept(content: str, group: str = "") -> ProductCandidate:
    """Return a copy of acme's fan kept from a binding, from a file of ``group``."""
    return ProductCandidate(
        "acme", "fan", "Fan", SOURCE_CACHED, content, model="*", kept_group=group
    )


def _catalog(*candidates: ProductCandidate) -> ProfileCatalog:
    """Return a catalog offering exactly these candidates."""
    return ProfileCatalog(candidates={c.key: c for c in candidates})


def _lines(*candidates: ProductCandidate) -> list[list[tuple[str, str]]]:
    """Return the list's lines as the (source, directory) of each file, head first."""
    return [
        [(c.source, c.group) for c in line.editions]
        for line in _catalog(*candidates).lines()
    ]


class TestTheDirectorySaysTheSdk:
    """A file is told from its product's other one by where it is, not by a name."""

    def test_both_files_are_the_same_product(self) -> None:
        """One id and one name; only the directory differs."""
        classic, neo = _fan(GROUP_CLASSIC), _fan(GROUP_NEO)

        assert (classic.id, classic.name) == (neo.id, neo.name) == ("acme/fan", "Fan-*")
        assert (classic.group, neo.group) == (GROUP_CLASSIC, GROUP_NEO)
        assert classic.key != neo.key

    def test_a_kept_copy_remembers_the_directory_it_was_bound_from(self) -> None:
        """It has no location to read it off."""
        assert _kept("neo-1", GROUP_NEO).group == GROUP_NEO
        # One kept before the directories were told apart is for either SDK.
        assert _kept("classic-1").group == ""

    def test_a_location_says_more_than_what_was_kept(self) -> None:
        """A file where it is filed is in that directory, whatever came with it."""
        candidate = ProductCandidate(
            "acme",
            "fan",
            "Fan",
            SOURCE_REPO,
            "h",
            location="vendors/acme/neo/fan.yaml",
            kept_group=GROUP_CLASSIC,
        )

        assert candidate.group == GROUP_NEO


class TestFileForAnSdk:
    """Which file of a line a device of an SDK is bound to."""

    def test_each_sdk_gets_the_file_in_its_directory(self) -> None:
        """Classic devices the one in ``classic/``, Neo devices the one in ``neo/``."""
        line = ProductLine((_fan(GROUP_CLASSIC), _fan(GROUP_NEO)))

        assert line.for_sdk(CLASSIC) is line.editions[0]
        assert line.for_sdk(NEO) is line.editions[1]

    def test_an_sdk_not_known_yet_is_answered_with_the_head(self) -> None:
        """Before a device is picked, the line goes by its first file."""
        line = ProductLine((_fan(GROUP_CLASSIC), _fan(GROUP_NEO)))

        assert line.for_sdk(None) is line.head
        assert line.key == line.head.key

    @pytest.mark.parametrize(
        ("group", "served", "refused"),
        [(GROUP_CLASSIC, CLASSIC, NEO), (GROUP_NEO, NEO, CLASSIC)],
    )
    def test_a_product_filed_for_one_sdk_has_nothing_for_the_other(
        self, group: str, served: str, refused: str
    ) -> None:
        """No file in the other directory, and none in neither to fall back on."""
        line = ProductLine((_fan(group),))

        assert line.for_sdk(served) is line.head
        assert line.for_sdk(refused) is None

    @pytest.mark.parametrize("sdk", [CLASSIC, NEO])
    def test_a_file_in_neither_directory_is_for_either(self, sdk: str) -> None:
        """A file of the user's own, which says nothing of the SDK."""
        line = ProductLine((_fan("", SOURCE_LOCAL),))

        assert line.for_sdk(sdk) is line.head

    @pytest.mark.parametrize(
        ("directories", "classic", "neo"),
        [
            (("", GROUP_NEO), "", GROUP_NEO),
            ((GROUP_CLASSIC, ""), GROUP_CLASSIC, ""),
            ((GROUP_CLASSIC, "", GROUP_NEO), GROUP_CLASSIC, GROUP_NEO),
            # The order the line holds them in does not matter.
            ((GROUP_NEO, "", GROUP_CLASSIC), GROUP_CLASSIC, GROUP_NEO),
        ],
    )
    def test_the_sdks_directory_is_looked_in_before_a_file_in_neither(
        self, directories: tuple[str, ...], classic: str, neo: str
    ) -> None:
        """The file in neither stands in only where the SDK has none of its own."""
        line = ProductLine(tuple(_fan(group, SOURCE_LOCAL) for group in directories))

        for sdk, wanted in ((CLASSIC, classic), (NEO, neo)):
            found = line.for_sdk(sdk)
            assert found is not None
            assert found.group == wanted

    def test_a_line_says_which_candidates_it_holds(self) -> None:
        """Either file's key names the line."""
        line = ProductLine((_fan(GROUP_CLASSIC), _fan(GROUP_NEO)))

        assert line.holds(_fan(GROUP_CLASSIC).key)
        assert line.holds(_fan(GROUP_NEO).key)
        assert not line.holds(_fan(GROUP_CLASSIC, SOURCE_REPO).key)


class TestLines:
    """What the catalog makes one line of."""

    def test_the_two_files_of_a_product_are_one_line(self) -> None:
        """Headed by the classic one, whichever the catalog holds first."""
        assert _lines(_fan(GROUP_NEO), _fan(GROUP_CLASSIC)) == [
            [(SOURCE_BUILTIN, GROUP_CLASSIC), (SOURCE_BUILTIN, GROUP_NEO)]
        ]

    def test_a_file_in_neither_directory_and_one_in_a_directory_are_one_line(
        self,
    ) -> None:
        """The user's folder may hold a product both ways; it is still one product."""
        assert _lines(
            _fan(GROUP_NEO, SOURCE_LOCAL),
            _fan("", SOURCE_LOCAL),
            _fan(GROUP_CLASSIC, SOURCE_LOCAL),
        ) == [
            [
                (SOURCE_LOCAL, GROUP_CLASSIC),
                (SOURCE_LOCAL, ""),
                (SOURCE_LOCAL, GROUP_NEO),
            ]
        ]

    def test_identical_copies_from_two_places_are_still_one_line(self) -> None:
        """The shipped pair and the repository's unchanged pair: nothing to pick."""
        assert _lines(
            _fan(GROUP_CLASSIC),
            _fan(GROUP_NEO),
            _fan(GROUP_CLASSIC, SOURCE_REPO),
            _fan(GROUP_NEO, SOURCE_REPO),
        ) == [[(SOURCE_BUILTIN, GROUP_CLASSIC), (SOURCE_BUILTIN, GROUP_NEO)]]

    @pytest.mark.parametrize(
        ("classic", "neo"),
        [("classic-2", "neo-1"), ("classic-1", "neo-2"), ("classic-2", "neo-2")],
        ids=["classic-changed", "neo-changed", "both-changed"],
    )
    def test_a_place_whose_copy_of_either_file_differs_is_its_own_line(
        self, classic: str, neo: str
    ) -> None:
        """A real choice: each line pairs the files from one place."""
        assert _lines(
            _fan(GROUP_CLASSIC),
            _fan(GROUP_NEO),
            _fan(GROUP_CLASSIC, SOURCE_REPO, classic),
            _fan(GROUP_NEO, SOURCE_REPO, neo),
        ) == [
            [(SOURCE_BUILTIN, GROUP_CLASSIC), (SOURCE_BUILTIN, GROUP_NEO)],
            [(SOURCE_REPO, GROUP_CLASSIC), (SOURCE_REPO, GROUP_NEO)],
        ]

    def test_the_same_content_in_both_directories_is_still_two_files(self) -> None:
        """Most products map the same on both SDKs; each directory has its file."""
        assert _lines(
            _fan(GROUP_CLASSIC, content="same"), _fan(GROUP_NEO, content="same")
        ) == [[(SOURCE_BUILTIN, GROUP_CLASSIC), (SOURCE_BUILTIN, GROUP_NEO)]]

    @pytest.mark.parametrize("group", [GROUP_NEO, ""])
    def test_a_kept_copy_of_one_file_is_folded_into_the_line(self, group: str) -> None:
        """A binding keeps the file it bound; while that file stands, it is the file.

        So is a copy kept before the directory was remembered.
        """
        assert _lines(_fan(GROUP_CLASSIC), _fan(GROUP_NEO), _kept("neo-1", group)) == [
            [(SOURCE_BUILTIN, GROUP_CLASSIC), (SOURCE_BUILTIN, GROUP_NEO)]
        ]

    def test_a_kept_copy_takes_the_file_it_lacks_from_a_later_place(self) -> None:
        """Kept copies come before the repository's; the line is still whole."""
        assert _lines(
            _kept("classic-1", GROUP_CLASSIC),
            _fan(GROUP_CLASSIC, SOURCE_REPO),
            _fan(GROUP_NEO, SOURCE_REPO),
        ) == [[(SOURCE_CACHED, GROUP_CLASSIC), (SOURCE_REPO, GROUP_NEO)]]

    def test_a_kept_copy_that_differs_is_a_line_of_its_own(self) -> None:
        """An older version of one file is offered to the SDK it was written for."""
        catalog = _catalog(
            _fan(GROUP_CLASSIC), _fan(GROUP_NEO), _kept("old", GROUP_CLASSIC)
        )

        current, older = catalog.lines()

        assert [c.source for c in current.editions] == [SOURCE_BUILTIN, SOURCE_BUILTIN]
        assert [c.source for c in older.editions] == [SOURCE_CACHED]
        assert older.for_sdk(CLASSIC) is older.head
        assert older.for_sdk(NEO) is None
        assert [line.key for line in catalog.lines(sdk=NEO)] == [current.key]

    def test_two_kept_copies_are_two_lines(self) -> None:
        """Each is a version of its own, whatever directory it was kept from."""
        assert _lines(_kept("old", GROUP_CLASSIC), _kept("older", GROUP_NEO)) == [
            [(SOURCE_CACHED, GROUP_CLASSIC)],
            [(SOURCE_CACHED, GROUP_NEO)],
        ]

    def test_an_unchanged_copy_in_the_users_folder_heads_the_line(self) -> None:
        """The user's folder is first in list order, and the line keeps both SDKs."""
        mine = _fan("", SOURCE_LOCAL, "classic-1")
        catalog = _catalog(_fan(GROUP_CLASSIC), _fan(GROUP_NEO), mine)

        [line] = catalog.lines()

        assert line.head is mine
        neo = line.for_sdk(NEO)
        assert neo is not None
        assert (neo.source, neo.group) == (SOURCE_BUILTIN, GROUP_NEO)
        assert line.for_sdk(CLASSIC) is mine

    def test_a_file_of_the_users_that_differs_is_a_line_for_either_sdk(self) -> None:
        """A file dropped in the folder is in no directory, so it is for both."""
        mine = _fan("", SOURCE_LOCAL, "mine")
        catalog = _catalog(_fan(GROUP_CLASSIC), _fan(GROUP_NEO), mine)

        own, shipped = catalog.lines()

        assert own.editions == (mine,)
        assert own.for_sdk(CLASSIC) is own.for_sdk(NEO) is mine
        assert len(shipped.editions) == 2

    def test_two_files_in_one_directory_are_two_lines(self) -> None:
        """Each line holds one file for an SDK; two are a choice between them."""
        other = ProductCandidate(
            "acme",
            "fan",
            "Fan",
            SOURCE_LOCAL,
            "neo-2",
            location="acme/neo/fan_v2.yaml",
            model="*",
        )

        assert _lines(
            _fan(GROUP_CLASSIC, SOURCE_LOCAL), _fan(GROUP_NEO, SOURCE_LOCAL), other
        ) == [
            [(SOURCE_LOCAL, GROUP_CLASSIC), (SOURCE_LOCAL, GROUP_NEO)],
            [(SOURCE_LOCAL, GROUP_NEO)],
        ]

    def test_lines_are_narrowed_to_a_vendor_and_to_an_sdk(self) -> None:
        """A line with no file for the SDK is left out, and so is its vendor."""
        breeze = ProductCandidate(
            "zeta",
            "breeze",
            "Breeze",
            SOURCE_REPO,
            "h",
            location="vendors/zeta/neo/breeze.yaml",
        )
        catalog = _catalog(_fan(GROUP_CLASSIC), _fan(GROUP_NEO), breeze)

        assert [line.head.id for line in catalog.lines()] == ["acme/fan", "zeta/breeze"]
        assert [line.head.id for line in catalog.lines("zeta")] == ["zeta/breeze"]
        assert [line.head.id for line in catalog.lines(sdk=CLASSIC)] == ["acme/fan"]
        assert catalog.vendors() == {"acme": 1, "zeta": 1}
        assert catalog.vendors(NEO) == {"acme": 1, "zeta": 1}
        assert catalog.vendors(CLASSIC) == {"acme": 1}


class TestLineOfACandidate:
    """Which line a candidate is picked as, by its key."""

    def test_either_file_of_a_line_names_the_line(self) -> None:
        """The key the list offered, or the one a device was bound to."""
        classic, neo = _fan(GROUP_CLASSIC), _fan(GROUP_NEO)
        catalog = _catalog(classic, neo)

        [line] = catalog.lines()

        assert catalog.line_of(classic.key) == line
        assert catalog.line_of(neo.key) == line

    def test_a_copy_the_list_does_not_show_is_picked_with_the_files_beside_it(
        self,
    ) -> None:
        """The repository's unchanged pair is folded away, and is still a pair."""
        repo_classic = _fan(GROUP_CLASSIC, SOURCE_REPO)
        repo_neo = _fan(GROUP_NEO, SOURCE_REPO)
        catalog = _catalog(_fan(GROUP_CLASSIC), _fan(GROUP_NEO), repo_classic, repo_neo)
        assert len(catalog.lines()) == 1

        line = catalog.line_of(repo_neo.key)

        assert line is not None
        assert line.editions == (repo_classic, repo_neo)

    def test_a_key_nothing_is_offered_under_has_no_line(self) -> None:
        """The product was taken away between the list and the pick."""
        assert _catalog(_fan(GROUP_CLASSIC)).line_of("builtin:gone.yaml") is None


class TestFilesOfASourceForAnSdk:
    """What a device bound from one source is brought up to date with."""

    def test_the_sdks_directory_is_looked_in_before_a_file_in_neither(self) -> None:
        """As when the product is picked."""
        classic, either, neo = (
            _fan(GROUP_CLASSIC, SOURCE_LOCAL),
            _fan("", SOURCE_LOCAL),
            _fan(GROUP_NEO, SOURCE_LOCAL),
        )

        assert _catalog(classic, either, neo).editions(
            "acme/fan", SOURCE_LOCAL, NEO
        ) == [neo]
        assert _catalog(classic, either).editions("acme/fan", SOURCE_LOCAL, NEO) == [
            either
        ]
        assert _catalog(classic).editions("acme/fan", SOURCE_LOCAL, NEO) == []

    def test_only_that_sources_files_count(self) -> None:
        """A binding follows the copy it was made from."""
        catalog = _catalog(_fan(GROUP_CLASSIC), _fan(GROUP_NEO, SOURCE_REPO))

        assert catalog.editions("acme/fan", SOURCE_BUILTIN, NEO) == []
        assert catalog.editions("acme/fan", SOURCE_REPO, CLASSIC) == []
        assert catalog.editions("acme/other", SOURCE_BUILTIN, CLASSIC) == []


class TestTheShippedProducts:
    """Espressif's own products, as the integration ships them."""

    def test_every_shipped_product_is_one_line_of_two_files(self) -> None:
        """35 lines for 70 files: the classic one, then the Neo one, one name."""
        products, _ = scan_builtin(SOURCE_BUILTIN)
        catalog = _catalog(*(c for c in products if c.vendor == BUILTIN_VENDOR))

        lines = catalog.lines(BUILTIN_VENDOR)

        assert len(lines) == 35
        for line in lines:
            classic, neo = line.editions
            assert (classic.group, neo.group) == (GROUP_CLASSIC, GROUP_NEO)
            assert (classic.id, classic.name) == (neo.id, neo.name)
            assert line.for_sdk(CLASSIC) is classic
            assert line.for_sdk(NEO) is neo
        assert len(catalog.lines(BUILTIN_VENDOR, CLASSIC)) == 35
        assert len(catalog.lines(BUILTIN_VENDOR, NEO)) == 35
