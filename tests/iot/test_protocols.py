# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test how the local control protocols are told apart."""

import pytest

from custom_components.esp_weaver.iot.specs.protocols import (
    LOCAL_PROTOCOLS,
    PROTOCOL_CLASSIC,
    PROTOCOL_NEO,
    LocalProtocol,
    protocol_for_key,
    protocol_for_service,
)


class TestWhereEachAnswers:
    """The names here are the firmware's; a typo is a device nobody can reach."""

    def test_classic_is_esp_local_ctrl(self) -> None:
        """What RainMaker firmware has always advertised and served."""
        assert PROTOCOL_CLASSIC.mdns_type == "_esp_local_ctrl._tcp.local."
        assert PROTOCOL_CLASSIC.version_endpoint == "esp_local_ctrl/version"
        assert PROTOCOL_CLASSIC.session_endpoint == "esp_local_ctrl/session"
        assert PROTOCOL_CLASSIC.version_key == "local_ctrl"

    def test_neo_is_rmaker_local_ctrl(self) -> None:
        """What RainMaker Neo firmware advertises and serves."""
        assert PROTOCOL_NEO.mdns_type == "_esp_rmaker_ctrl._tcp.local."
        assert PROTOCOL_NEO.version_endpoint == "rmaker_local_ctrl/version"
        assert PROTOCOL_NEO.session_endpoint == "rmaker_local_ctrl/session"
        assert PROTOCOL_NEO.version_key == "rmaker_local_ctrl"

    def test_no_two_share_a_key_or_a_service(self) -> None:
        """Either would make one protocol answer for the other."""
        assert len({p.key for p in LOCAL_PROTOCOLS}) == len(LOCAL_PROTOCOLS)
        assert len({p.mdns_type for p in LOCAL_PROTOCOLS}) == len(LOCAL_PROTOCOLS)


class TestProtocolForKey:
    """What a config entry stores, read back."""

    @pytest.mark.parametrize("protocol", LOCAL_PROTOCOLS, ids=lambda p: p.key)
    def test_a_stored_key_names_its_protocol(self, protocol: LocalProtocol) -> None:
        """Each protocol is found again by the key it is stored under."""
        assert protocol_for_key(protocol.key) is protocol

    def test_an_entry_that_stores_nothing_is_classic(self) -> None:
        """Every entry made before Neo was supported stores no key."""
        assert protocol_for_key(None) is PROTOCOL_CLASSIC

    def test_a_key_nobody_knows_is_classic(self) -> None:
        """An entry is never left without a way to be reached."""
        assert protocol_for_key("something-newer") is PROTOCOL_CLASSIC


class TestProtocolForService:
    """What an mDNS announcement was made under, read as a protocol."""

    @pytest.mark.parametrize("protocol", LOCAL_PROTOCOLS, ids=lambda p: p.key)
    def test_a_service_type_names_its_protocol(self, protocol: LocalProtocol) -> None:
        """Each protocol is found by the service type it is browsed for."""
        assert protocol_for_service(protocol.mdns_type) is protocol

    def test_case_does_not_matter(self) -> None:
        """Names in mDNS are compared without regard to case."""
        assert protocol_for_service("_ESP_RMAKER_CTRL._TCP.LOCAL.") is PROTOCOL_NEO

    def test_another_service_is_no_protocol(self) -> None:
        """Something else on the network is not a device to control."""
        assert protocol_for_service("_http._tcp.local.") is None
