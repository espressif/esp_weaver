# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Tests for judging whether a product is for a device, from its SDK and its model."""

import pytest

from custom_components.esp_weaver.iot.specs.protocols import (
    PROTOCOL_CLASSIC,
    PROTOCOL_NEO,
)
from custom_components.esp_weaver.profiles.fit import (
    MISFIT_MODEL,
    MISFIT_SDK,
    misfit,
    reported_model,
    sdk_misfit,
)
from custom_components.esp_weaver.profiles.product import (
    GROUP_CLASSIC,
    GROUP_NEO,
    ProductCandidate,
    profile_group,
)
from custom_components.esp_weaver.profiles.schema import (
    MODEL_GENERIC,
    parse_profile_document,
)

LIGHTBULB = "esp.device.lightbulb"
SWITCH = "esp.device.switch"


def _product(model: str, *types: str, location: str = "") -> ProductCandidate:
    """Return a product of the given model declaring the given device types.

    ``location`` is where its file is, which is what files it under a set.
    """
    return ProductCandidate.from_parsed(
        parse_profile_document(
            {
                "version": 1,
                "model": model,
                "vendor": "acme",
                "product": "bulb",
                "product_label": "Bulb",
                "devices": [
                    {"type": device_type, "entities": []} for device_type in types
                ],
            },
            "acme/bulb",
        ),
        source="local",
        location=location,
    )


class TestProfileGroup:
    """The set a product is filed under is read from where its file is."""

    @pytest.mark.parametrize(
        ("location", "group"),
        [
            # As the integration ships them, relative to its profile directory.
            ("espressif/classic/switch.yaml", GROUP_CLASSIC),
            ("espressif/neo/switch.yaml", GROUP_NEO),
            # As the repository's index names them.
            ("vendors/espressif/classic/switch.yaml", GROUP_CLASSIC),
            ("vendors/espressif/neo/switch.yaml", GROUP_NEO),
            ("espressif\\neo\\switch.yaml", GROUP_NEO),
            # Directly under the vendor: filed under neither. The repository
            # refuses such a file; the user's folder may hold one.
            ("acme/plug.yaml", ""),
            ("vendors/acme/plug.yaml", ""),
            # A vendor, or a file, named like a set is not in one.
            ("neo/plug.yaml", ""),
            ("vendors/neo/plug.yaml", ""),
            ("acme/neo.yaml", ""),
            # A file of the user's own, and a copy with no path at all.
            ("plug.yaml", ""),
            ("", ""),
        ],
    )
    def test_the_directory_below_the_vendor_names_the_set(
        self, location: str, group: str
    ) -> None:
        """``classic`` or ``neo`` between the vendor and the file, and nothing else."""
        assert profile_group(location) == group

    def test_a_product_knows_its_set(self) -> None:
        """Said by the candidate, and in what diagnostics show of it."""
        product = _product("*", SWITCH, location="acme/neo/bulb.yaml")

        assert product.group == GROUP_NEO
        assert product.describe()["group"] == GROUP_NEO


class TestSdkMisfit:
    """A product filed under a set is for devices of that SDK alone."""

    @pytest.mark.parametrize(
        ("location", "sdk", "expected"),
        [
            ("acme/classic/bulb.yaml", PROTOCOL_CLASSIC.key, None),
            ("acme/neo/bulb.yaml", PROTOCOL_NEO.key, None),
            ("acme/classic/bulb.yaml", PROTOCOL_NEO.key, MISFIT_SDK),
            ("acme/neo/bulb.yaml", PROTOCOL_CLASSIC.key, MISFIT_SDK),
            # Filed under neither: for either.
            ("acme/bulb.yaml", PROTOCOL_CLASSIC.key, None),
            ("acme/bulb.yaml", PROTOCOL_NEO.key, None),
            # The device's SDK not known yet: nothing is ruled out.
            ("acme/classic/bulb.yaml", None, None),
            ("acme/neo/bulb.yaml", None, None),
        ],
    )
    def test_the_set_is_held_against_the_sdk_the_device_was_found_under(
        self, location: str, sdk: str | None, expected: str | None
    ) -> None:
        """The protocol's key and the set's name are the same word."""
        assert sdk_misfit(_product("*", SWITCH, location=location), sdk) == expected

    def test_the_sets_are_named_as_the_protocols_are_keyed(self) -> None:
        """What ties a directory to an mDNS service is this one pair of names."""
        assert (PROTOCOL_CLASSIC.key, PROTOCOL_NEO.key) == (GROUP_CLASSIC, GROUP_NEO)


class TestReportedModel:
    """The model is read out of the node config's ``info``."""

    def test_the_node_config_gives_its_model(self) -> None:
        """``info.model`` as the firmware reported it."""
        assert reported_model({"devices": [], "info": {"model": "A1"}}) == "A1"

    def test_a_node_config_without_a_model_gives_none(self) -> None:
        """No ``info``, an ``info`` without a model, or an empty one: None."""
        assert reported_model({"devices": []}) is None
        assert reported_model({"info": {}}) is None
        assert reported_model({"info": {"model": ""}}) is None
        assert reported_model({"info": "not a mapping"}) is None


class TestMisfit:
    """A product is for the model it names, and nothing else."""

    def test_the_named_model_fits(self) -> None:
        """Byte for byte the product's model: the product's device."""
        assert misfit(_product("A1", LIGHTBULB), "A1") is None

    def test_another_model_is_a_misfit(self) -> None:
        """A vendor's A2 is not its A1."""
        assert misfit(_product("A1", LIGHTBULB), "A2") == MISFIT_MODEL

    def test_no_model_reported_is_a_misfit_for_a_product_naming_one(self) -> None:
        """A product names a model; a device that gives none is not it."""
        assert misfit(_product("A1", LIGHTBULB), None) == MISFIT_MODEL

    def test_a_star_product_is_for_the_star_model_only(self) -> None:
        """``*`` is not a wildcard: a reference profile fits reference firmware."""
        product = _product(MODEL_GENERIC, LIGHTBULB)

        assert misfit(product, MODEL_GENERIC) is None
        assert misfit(product, "A2") == MISFIT_MODEL
        assert misfit(product, None) == MISFIT_MODEL

    def test_device_types_are_not_judged(self) -> None:
        """What the device is made of is settled entity by entity, after the read.

        A product declaring a lightbulb fits a device of its model whatever
        the device reports it is made of; the resolver sorts that out.
        """
        assert misfit(_product("A1", LIGHTBULB), "A1") is None
        assert misfit(_product("A1", LIGHTBULB, SWITCH), "A1") is None
        assert misfit(_product("A1"), "A1") is None
