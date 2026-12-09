# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test the Neo client against a node that speaks the real wire protocol.

Nothing is patched: the shipped HTTP transport, handshake and encryption talk
over loopback to ``NeoHttpDevice``.
"""

from collections.abc import Generator
import copy

import pytest

from custom_components.esp_weaver.iot.client.client import ESPLocalCtrlClient
from custom_components.esp_weaver.iot.client.neo_client import RMakerNeoClient
from custom_components.esp_weaver.iot.client.node_reader import read_node
from custom_components.esp_weaver.iot.client.security_validator import (
    ESPSecurityManager,
)
from custom_components.esp_weaver.iot.discovered_device import DiscoveredDevice
from custom_components.esp_weaver.iot.parsers.neo_node import classic_node_config
from custom_components.esp_weaver.iot.parsers.property_parser import (
    get_raw_config,
    get_raw_params,
)
from custom_components.esp_weaver.iot.specs.device_specs import PARAMS_PROPERTY_INDEX
from custom_components.esp_weaver.iot.specs.keys import (
    KEY_POP_REQUIRED,
    KEY_SECURITY_VERSION,
)
from custom_components.esp_weaver.iot.specs.protocols import (
    PROTOCOL_CLASSIC,
    PROTOCOL_NEO,
)
from tests.iot.neo_fake import NEO_LIGHT, NEO_LIGHT_PARAMS, NeoHttpDevice

pytestmark = pytest.mark.usefixtures("socket_enabled")

POP = "abcd1234"
HOST = "127.0.0.1"


@pytest.fixture
def device() -> Generator[NeoHttpDevice]:
    """A Neo light answering on a loopback port."""
    device = NeoHttpDevice(
        copy.deepcopy(NEO_LIGHT), copy.deepcopy(NEO_LIGHT_PARAMS), pop=POP
    )
    device.start()
    yield device
    device.stop()


@pytest.fixture
def closing_device() -> Generator[NeoHttpDevice]:
    """The same light behind a server that closes after each answer."""
    device = NeoHttpDevice(
        copy.deepcopy(NEO_LIGHT),
        copy.deepcopy(NEO_LIGHT_PARAMS),
        pop=POP,
        keep_alive=False,
    )
    device.start()
    yield device
    device.stop()


def _client(device: NeoHttpDevice, pop: str = POP) -> RMakerNeoClient:
    return RMakerNeoClient("neo-node-1", HOST, port=device.port, pop=pop)


async def test_a_node_that_closes_after_every_answer(
    closing_device: NeoHttpDevice,
) -> None:
    """The session outlives the connection: one handshake, many connections.

    Nothing in the answer says the connection is about to close, so each
    request finds it closed by using it, and is sent again on a new one.
    """
    device = closing_device
    client = _client(device)
    try:
        assert await client.connect()

        properties = await client.get_property_values()
        assert get_raw_config(properties) == classic_node_config(NEO_LIGHT)
        assert get_raw_params(properties) == NEO_LIGHT_PARAMS
        assert await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false}}']
        )
        assert device.firmware.params["Light"]["Power"] is False
        assert await client.is_connected()

        assert device.handshakes == 1
        assert device.connections > 10
        # No request reached the handlers twice.
        reads = [r for r in device.firmware.requests if r[0] != "set_params"]
        assert len(reads) == len(set(reads))
        assert (
            device.firmware.requests.count(("set_params", {"Light": {"Power": False}}))
            == 1
        )
    finally:
        await client.disconnect()


async def test_a_session_reads_and_writes(device: NeoHttpDevice) -> None:
    """One handshake carries every fragment of both documents and a write."""
    client = _client(device)
    try:
        assert await client.connect()

        properties = await client.get_property_values()
        assert get_raw_config(properties) == classic_node_config(NEO_LIGHT)
        assert get_raw_params(properties) == NEO_LIGHT_PARAMS

        assert await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false, "Light Mode": 2}}']
        )
        assert device.firmware.params["Light"]["Power"] is False

        # The write shows in the next read, on the session already open.
        params = get_raw_params(await client.get_property_values())
        assert params is not None
        assert params["Light"]["Light Mode"] == 2
        assert await client.is_connected()
        assert device.handshakes == 1
        # Kept alive, so the one connection carried all of it.
        assert device.connections == 1
    finally:
        await client.disconnect()


async def test_a_refused_write_leaves_the_session_usable(
    device: NeoHttpDevice,
) -> None:
    """The cipher stream stays in step across an answer that says "fail"."""
    client = _client(device)
    try:
        assert await client.connect()
        device.firmware.refuse_writes = True

        assert not await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false}}']
        )

        assert get_raw_params(await client.get_property_values()) == NEO_LIGHT_PARAMS
        assert device.handshakes == 1
    finally:
        await client.disconnect()


async def test_a_wrong_pop_opens_nothing(device: NeoHttpDevice) -> None:
    """The device refuses the proof, and the client reports no connection."""
    client = _client(device, pop="wrong-pop")
    try:
        assert not await client.connect()
        assert not await client.is_connected()
        assert device.firmware.requests == []
    finally:
        await client.disconnect()


async def test_a_node_that_restarted_is_noticed_and_reconnected(
    device: NeoHttpDevice,
) -> None:
    """The cookie names a session the node no longer has: fail once, recover."""
    client = _client(device)
    try:
        assert await client.connect()
        assert await client.get_property_values() is not None

        device.restart_session()

        assert await client.get_property_values() is None
        assert not await client.is_connected()

        # The next poll is what brings it back, with a handshake of its own.
        properties = await client.get_property_values()
        assert get_raw_params(properties) == NEO_LIGHT_PARAMS
        assert device.handshakes == 2
    finally:
        await client.disconnect()


async def test_another_client_takes_the_session(device: NeoHttpDevice) -> None:
    """A node holds one session; a second client arriving ends the first's."""
    first = _client(device)
    second = _client(device)
    try:
        assert await first.connect()
        assert await second.connect()

        assert await first.get_property_values() is None

        # Each recovers by taking the session back; neither is left stuck.
        assert await first.get_property_values() is not None
        assert await second.get_property_values() is None
        assert await second.get_property_values() is not None
    finally:
        await first.disconnect()
        await second.disconnect()


async def test_a_node_that_went_away_is_a_failed_read(device: NeoHttpDevice) -> None:
    """Nothing listening any more is a lost connection, not an exception."""
    client = _client(device)
    try:
        assert await client.connect()
        device.stop()

        assert await client.get_property_values() is None
        assert not await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false}}']
        )
    finally:
        await client.disconnect()


async def test_the_setup_flow_reads_a_neo_node(device: NeoHttpDevice) -> None:
    """What the config flow does to list a device's entities, on Neo."""
    discovered = DiscoveredDevice(
        ip=HOST,
        node_id="neo-node-1",
        port=device.port,
        protocol=PROTOCOL_NEO,
        security_version=1,
        pop=POP,
    )

    read = await read_node(discovered)

    assert read == (classic_node_config(NEO_LIGHT), NEO_LIGHT_PARAMS)
    # A throwaway session: opened, read from, and left.
    assert device.handshakes == 1


async def test_the_security_check_asks_the_neo_version_document(
    device: NeoHttpDevice,
) -> None:
    """Security 1 with a PoP, said by the node itself and so cached."""
    security = ESPSecurityManager()

    info = await security.detect_device_security(HOST, device.port, PROTOCOL_NEO)

    assert info == {KEY_SECURITY_VERSION: 1, KEY_POP_REQUIRED: True}
    assert await security.ask_device_security(HOST, device.port, PROTOCOL_NEO) == 1


async def test_the_classic_version_document_is_not_there(
    device: NeoHttpDevice,
) -> None:
    """Asked as a classic device, a Neo node states nothing."""
    security = ESPSecurityManager()

    assert (
        await security.ask_device_security(HOST, device.port, PROTOCOL_CLASSIC) is None
    )


@pytest.mark.parametrize(("pop", "accepted"), [(POP, True), ("wrong-pop", False)])
async def test_the_pop_the_user_typed_is_tried_on_the_neo_endpoints(
    device: NeoHttpDevice, pop: str, accepted: bool
) -> None:
    """The flow's PoP check opens a real session, or learns that it cannot."""
    security = ESPSecurityManager()

    assert (
        await security.test_pop_connection(HOST, pop, device.port, PROTOCOL_NEO)
        is accepted
    )


async def test_a_classic_client_cannot_open_a_neo_node(device: NeoHttpDevice) -> None:
    """The endpoints differ, so the protocol has to be known before connecting."""
    client = ESPLocalCtrlClient("neo-node-1", HOST, port=device.port, pop=POP)
    try:
        assert not await client.connect()
    finally:
        await client.disconnect()
