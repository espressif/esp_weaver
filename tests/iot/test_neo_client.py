# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test the RainMaker Neo local control client."""

from collections.abc import AsyncGenerator, Generator
import copy
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from cryptography.exceptions import InvalidTag
import pytest

from custom_components.esp_weaver.iot.client import neo_client
from custom_components.esp_weaver.iot.client.client import ESPLocalCtrlClient
from custom_components.esp_weaver.iot.client.neo_client import (
    MAX_DOCUMENT_SIZE,
    RMakerNeoClient,
)
from custom_components.esp_weaver.iot.local_ctrl.const import QUERY_TIMEOUT
from custom_components.esp_weaver.iot.parsers.neo_node import classic_node_config
from custom_components.esp_weaver.iot.parsers.property_parser import (
    get_raw_config,
    get_raw_params,
    params_fault,
)
from custom_components.esp_weaver.iot.specs.device_specs import PARAMS_PROPERTY_INDEX
from tests.iot.neo_fake import (
    FRAGMENT_SIZE,
    NEO_LIGHT,
    NEO_LIGHT_PARAMS,
    NeoFirmware,
    NeoTransport,
    PlainSecurity,
    pb,
)

LOCAL_CTRL = "custom_components.esp_weaver.iot.client.client.local_ctrl"


def _fragment(
    payload: bytes = b"", *, offset: int = 0, total: int = 0, status: int = pb.Success
) -> bytes:
    """Return one RespGetData as a device would answer it."""
    response = pb.RMakerLocalCtrlPayload()
    response.msg = pb.TypeRespGetData
    response.respGetData.Status = status
    response.respGetData.Buf.Offset = offset
    response.respGetData.Buf.Payload = payload
    response.respGetData.Buf.TotalLen = total
    return response.SerializeToString()


@pytest.fixture
def firmware() -> NeoFirmware:
    """A Neo light, holding its own copy of what it reports."""
    return NeoFirmware(copy.deepcopy(NEO_LIGHT), copy.deepcopy(NEO_LIGHT_PARAMS))


@pytest.fixture
def transport(firmware: NeoFirmware) -> NeoTransport:
    """The way to the light's handlers."""
    return NeoTransport(firmware)


@pytest.fixture
def local_ctrl(transport: NeoTransport) -> Generator[MagicMock]:
    """The handshake, standing in: it hands out the transport and succeeds."""
    with patch(LOCAL_CTRL) as module:
        module.get_transport = AsyncMock(return_value=transport)
        module.build_security = AsyncMock(return_value=PlainSecurity())
        module.establish_session = AsyncMock(return_value=True)
        yield module


@pytest.fixture
async def client(local_ctrl: MagicMock) -> AsyncGenerator[RMakerNeoClient]:
    """A client with its session open."""
    client = RMakerNeoClient("neo-node-1", "192.168.1.50", pop="abcd1234")
    assert await client.connect()
    yield client
    await client.disconnect()


@pytest.fixture
def lost(client: RMakerNeoClient) -> MagicMock:
    """Hears of a connection the client gave up on."""
    callback = MagicMock()
    client.set_connection_error_callback(callback)
    return callback


class TestOpeningTheSession:
    """The handshake is the classic one, carried out on Neo's endpoints."""

    async def test_the_handshake_goes_to_the_neo_endpoints(
        self, client: RMakerNeoClient, local_ctrl: MagicMock, transport: NeoTransport
    ) -> None:
        """Asking the classic endpoints of a Neo node is asking nobody."""
        local_ctrl.build_security.assert_awaited_once_with(
            transport,
            1,
            "abcd1234",
            version_endpoint="rmaker_local_ctrl/version",
            version_block="rmaker_local_ctrl",
        )
        local_ctrl.establish_session.assert_awaited_once_with(
            transport,
            local_ctrl.build_security.return_value,
            "rmaker_local_ctrl/session",
        )

    async def test_the_classic_client_keeps_the_classic_endpoints(
        self, local_ctrl: MagicMock, transport: NeoTransport
    ) -> None:
        """What every device already set up is reached on does not move."""
        classic = ESPLocalCtrlClient("node", "192.168.1.51", security_mode=0)
        with patch.object(classic, "_start_message_listener", new_callable=AsyncMock):
            assert await classic.connect()

        local_ctrl.build_security.assert_awaited_once_with(
            transport,
            0,
            "",
            version_endpoint="esp_local_ctrl/version",
            version_block="local_ctrl",
        )
        local_ctrl.establish_session.assert_awaited_once_with(
            transport, local_ctrl.build_security.return_value, "esp_local_ctrl/session"
        )
        await classic.disconnect()

    async def test_nothing_listens_on_the_socket(
        self, client: RMakerNeoClient, transport: NeoTransport
    ) -> None:
        """A Neo node sends answers only, and each request waits for its own."""
        assert client._http_listener is None
        assert client.has_session
        # Each answer is waited for, so a silent device is given up on sooner
        # than the connection's own timeout would.
        assert transport.timeout == QUERY_TIMEOUT

    async def test_a_callback_for_reports_is_kept_and_never_called(
        self, client: RMakerNeoClient
    ) -> None:
        """The connection manager registers one whichever protocol it is."""
        callback = MagicMock()

        client.add_message_callback(callback)
        await client.get_property_values()

        callback.assert_not_called()


class TestReading:
    """The node config and the params, pulled a fragment at a time."""

    async def test_what_is_read_is_the_two_classic_properties(
        self, client: RMakerNeoClient
    ) -> None:
        """The object model first, the values second, as classic has them."""
        properties = await client.get_property_values()

        assert properties is not None
        assert [prop["name"] for prop in properties] == ["config", "params"]
        assert properties[PARAMS_PROPERTY_INDEX]["name"] == "params"
        assert get_raw_config(properties) == classic_node_config(NEO_LIGHT)
        assert get_raw_params(properties) == NEO_LIGHT_PARAMS

    async def test_params_that_are_not_json_are_handed_on_as_they_came(
        self, client: RMakerNeoClient, firmware: NeoFirmware, lost: MagicMock
    ) -> None:
        """The device answered: the fault is in what it said, not in the session."""
        spoiled = b'{"Light": {"Name": "The "Best" Light", "Power": true}}'
        firmware.params = spoiled  # type: ignore[assignment]

        properties = await client.get_property_values()

        assert properties is not None
        assert properties[PARAMS_PROPERTY_INDEX]["value"] == spoiled
        # Read the way the poll reads a classic node's: no values, and why.
        assert not get_raw_params(properties)
        fault = params_fault(properties)
        assert fault is not None
        assert "Best" in fault
        lost.assert_not_called()
        assert await client.is_connected()

    async def test_each_document_is_pulled_from_the_start_in_order(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """Offset 0 builds the document; each later offset continues it."""
        await client.get_property_values()

        config_len = len(json.dumps(NEO_LIGHT).encode())
        params_len = len(json.dumps(NEO_LIGHT_PARAMS).encode())
        assert config_len > 2 * FRAGMENT_SIZE, "the config is meant to span fragments"
        assert firmware.requests == [
            *(("get_config", offset) for offset in range(0, config_len, FRAGMENT_SIZE)),
            *(("get_params", offset) for offset in range(0, params_len, FRAGMENT_SIZE)),
        ]

    async def test_a_document_that_ends_on_a_fragment_boundary(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """The last full fragment is the end; nothing is asked for after it."""
        base = len(json.dumps({"Light": {"Name": ""}}).encode())
        firmware.params = {"Light": {"Name": "x" * (2 * FRAGMENT_SIZE - base)}}
        assert len(json.dumps(firmware.params).encode()) == 2 * FRAGMENT_SIZE

        properties = await client.get_property_values()

        assert get_raw_params(properties) == firmware.params
        assert [r for r in firmware.requests if r[0] == "get_params"] == [
            ("get_params", 0),
            ("get_params", FRAGMENT_SIZE),
        ]

    async def test_text_outside_ascii_split_across_fragments(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """Fragments are cut by bytes; a character may straddle two of them."""
        firmware.params = {"Light": {"Name": "客厅的灯" * 40}}

        properties = await client.get_property_values()

        assert get_raw_params(properties) == firmware.params

    async def test_a_node_with_no_values_reads_as_no_params(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """An empty params document is an answer, not a failed read."""
        firmware.params = {}

        properties = await client.get_property_values()

        assert properties is not None
        assert properties[PARAMS_PROPERTY_INDEX]["value"] == {}
        assert await client.is_connected()

    async def test_a_read_reopens_a_session_that_was_lost(
        self, client: RMakerNeoClient, local_ctrl: MagicMock
    ) -> None:
        """As the classic client does: a read is what brings a node back."""
        client.mark_connection_error()

        properties = await client.get_property_values()

        assert properties is not None
        assert local_ctrl.establish_session.await_count == 2

    async def test_a_node_that_cannot_be_reconnected_reads_as_none(
        self, client: RMakerNeoClient, local_ctrl: MagicMock
    ) -> None:
        """Nothing is asked of a session that could not be opened."""
        client.mark_connection_error()
        local_ctrl.establish_session.return_value = False

        assert await client.get_property_values() is None


class TestAReadThatFails:
    """Whatever goes wrong, the answer is None and the connection is given up."""

    async def _assert_lost(self, client: RMakerNeoClient, lost: MagicMock) -> None:
        assert await client.get_property_values() is None
        lost.assert_called_once_with("neo-node-1")
        assert not await client.is_connected()

    async def test_the_device_cannot_be_reached(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """The transport says so with RuntimeError."""
        transport.failure = RuntimeError("Connection Failure : timed out")

        await self._assert_lost(client, lost)

    async def test_the_device_refuses(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """A status other than Success carries no fragment."""
        transport.canned = _fragment(status=pb.NoMemory)

        await self._assert_lost(client, lost)

    async def test_the_answer_is_for_another_offset(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """Bytes from somewhere else in the document are not appended."""
        transport.canned = _fragment(b"abc", offset=FRAGMENT_SIZE, total=900)

        await self._assert_lost(client, lost)

    async def test_the_document_is_announced_as_enormous(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """A length no node config has is not followed to its end."""
        transport.canned = _fragment(b"{", total=MAX_DOCUMENT_SIZE + 1)

        await self._assert_lost(client, lost)

    async def test_the_document_takes_too_long_to_arrive(
        self,
        client: RMakerNeoClient,
        firmware: NeoFirmware,
        lost: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Fragments that each come in time are not followed for ever.

        Writes wait behind a read, so a device feeding it piece by piece is
        given up on like one that has stopped answering.
        """
        monkeypatch.setattr(neo_client, "DOCUMENT_TIMEOUT", 0.0)

        await self._assert_lost(client, lost)

        # The time is up once the first fragment is in, and the config has
        # more to come: no second one is asked for.
        assert firmware.requests == [("get_config", 0)]
        assert "get_config took more than 0 s" in caplog.text

    async def test_the_device_stops_before_the_end(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """An empty fragment ends the read; what was gathered is not a document."""
        transport.canned = _fragment(b"", total=500)

        await self._assert_lost(client, lost)

    async def test_the_document_is_not_an_object(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """Valid JSON that is not a node config is not passed up as one."""
        transport.canned = _fragment(b"[1, 2]", total=6)

        await self._assert_lost(client, lost)

    async def test_the_answer_does_not_decrypt_to_a_message(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """What a session the device has dropped looks like under sec1."""
        transport.canned = b"\xff\xff\xff\xff"

        await self._assert_lost(client, lost)

    async def test_the_answer_fails_authentication(
        self, client: RMakerNeoClient, lost: MagicMock
    ) -> None:
        """What a session the device has dropped looks like under sec2."""
        assert client.security_ctx is not None
        client.security_ctx.decrypt_data = MagicMock(side_effect=InvalidTag())

        await self._assert_lost(client, lost)


class TestWriting:
    """A write is the params JSON, sent to its own endpoint."""

    async def test_an_accepted_write_reaches_the_device_as_it_was_given(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """Keyed by device and param name, which are the ids Neo knows them by."""
        accepted = await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false}}']
        )

        assert accepted is True
        assert firmware.requests == [("set_params", {"Light": {"Power": False}})]
        assert firmware.params["Light"]["Power"] is False

    async def test_a_payload_given_as_a_mapping_is_sent_as_json(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """Whatever the caller holds, the device gets JSON."""
        assert await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], [{"Light": {"Light Mode": 2}}]
        )

        assert firmware.params["Light"]["Light Mode"] == 2

    async def test_a_refused_write_is_false_and_the_session_stands(
        self, client: RMakerNeoClient, firmware: NeoFirmware, lost: MagicMock
    ) -> None:
        """The device answered; it is the write that was wrong, not the link."""
        firmware.refuse_writes = True

        refused = await client.set_property_values(
            [PARAMS_PROPERTY_INDEX], ['{"Light": {"Power": false}}']
        )

        assert refused is False
        lost.assert_not_called()
        assert await client.is_connected()

    async def test_a_payload_that_is_not_json_is_refused(
        self, client: RMakerNeoClient, lost: MagicMock
    ) -> None:
        """The one thing the firmware says "fail" to."""
        assert (
            await client.set_property_values([PARAMS_PROPERTY_INDEX], ["not json"])
            is False
        )
        lost.assert_not_called()

    @pytest.mark.parametrize(
        "payload",
        [
            {"Light": {"Nonexistent": 1}},
            {"Nobody": {"Power": False}},
            {"Light": {"Light Mode": 7}},
            {"Light": {"Power": "off"}},
        ],
        ids=["param", "device", "bounds", "type"],
    )
    async def test_a_write_the_node_ignores_is_still_answered_success(
        self, client: RMakerNeoClient, firmware: NeoFirmware, payload: dict[str, Any]
    ) -> None:
        """The firmware leaves out what it cannot apply and says nothing of it.

        So "accepted" means the node took the request, not that every value
        in it is now set; the next read is what says what the node holds.
        """
        assert await client.set_property_values([PARAMS_PROPERTY_INDEX], [payload])

        assert firmware.params == NEO_LIGHT_PARAMS
        assert get_raw_params(await client.get_property_values()) == NEO_LIGHT_PARAMS

    @pytest.mark.parametrize(
        "failure",
        [RuntimeError("Server responded with error code 500"), OSError("reset")],
        ids=["status", "socket"],
    )
    async def test_a_write_that_cannot_be_sent_gives_up_the_connection(
        self,
        client: RMakerNeoClient,
        transport: NeoTransport,
        lost: MagicMock,
        failure: Exception,
    ) -> None:
        """False as for a refusal; the connection is what tells them apart."""
        transport.failure = failure

        assert (
            await client.set_property_values([PARAMS_PROPERTY_INDEX], ["{}"]) is False
        )
        lost.assert_called_once_with("neo-node-1")

    async def test_an_answer_that_is_not_the_status_gives_up_the_connection(
        self, client: RMakerNeoClient, transport: NeoTransport, lost: MagicMock
    ) -> None:
        """An empty answer is what the firmware sends when it has no memory left."""
        transport.canned = b""

        assert (
            await client.set_property_values([PARAMS_PROPERTY_INDEX], ["{}"]) is False
        )
        lost.assert_called_once_with("neo-node-1")

    async def test_nothing_is_sent_on_a_connection_already_lost(
        self, client: RMakerNeoClient, firmware: NeoFirmware
    ) -> None:
        """The caller reconnects and tries again; this does not do it for them."""
        client.mark_connection_error()

        assert (
            await client.set_property_values([PARAMS_PROPERTY_INDEX], ["{}"]) is False
        )
        assert firmware.requests == []

    async def test_nothing_is_sent_without_a_session(
        self, firmware: NeoFirmware
    ) -> None:
        """A client that never connected has nowhere to send to."""
        client = RMakerNeoClient("neo-node-1", "192.168.1.50")

        assert (
            await client.set_property_values([PARAMS_PROPERTY_INDEX], ["{}"]) is False
        )
        assert firmware.requests == []

    async def test_only_the_params_can_be_written(
        self, client: RMakerNeoClient, firmware: NeoFirmware, lost: MagicMock
    ) -> None:
        """The node config is read-only on Neo as it is on classic."""
        assert await client.set_property_values([0], ['{"info": {}}']) is False

        assert firmware.requests == []
        lost.assert_not_called()


class TestIsConnected:
    """The session is the cookie's, so a closed socket is not a lost one."""

    async def test_an_open_session_is_connected(self, client: RMakerNeoClient) -> None:
        """Straight after the handshake."""
        assert await client.is_connected()

    async def test_a_client_that_never_connected_is_not(self) -> None:
        """No session, no connection."""
        assert not await RMakerNeoClient("n", "192.168.1.50").is_connected()

    async def test_a_socket_the_server_closed_is_still_connected(
        self, client: RMakerNeoClient, transport: NeoTransport
    ) -> None:
        """The next request opens another and carries the same cookie."""
        transport.socket = MagicMock(return_value=None)  # type: ignore[method-assign]
        transport.is_socket_healthy = MagicMock(  # type: ignore[method-assign]
            return_value=False
        )

        assert await client.is_connected()

    async def test_a_socket_in_error_is_not_connected(
        self, client: RMakerNeoClient, transport: NeoTransport
    ) -> None:
        """Keepalive has found the device gone."""
        transport.socket = MagicMock(return_value=MagicMock())  # type: ignore[method-assign]
        transport.is_socket_healthy = MagicMock(  # type: ignore[method-assign]
            return_value=False
        )

        assert not await client.is_connected()

    async def test_a_socket_that_cannot_be_asked_is_not_connected(
        self, client: RMakerNeoClient, transport: NeoTransport
    ) -> None:
        """An error from the check itself is an answer too."""
        transport.socket = MagicMock(side_effect=OSError("bad descriptor"))  # type: ignore[method-assign]

        assert not await client.is_connected()

    async def test_a_marked_error_is_not_connected(
        self, client: RMakerNeoClient
    ) -> None:
        """Once given up on, it stays given up on until reconnected."""
        client.mark_connection_error()

        assert not await client.is_connected()

    async def test_a_disconnected_client_is_not_connected(
        self, client: RMakerNeoClient, transport: NeoTransport
    ) -> None:
        """Disconnecting releases the transport with the session."""
        await client.disconnect()

        assert transport.closed
        assert not await client.is_connected()

    async def test_a_session_whose_transport_went_is_not_connected(
        self, client: RMakerNeoClient
    ) -> None:
        """Bookkeeping that says there is a session is not believed alone."""
        client.transport = None

        assert not await client.is_connected()

    async def test_reading_without_a_transport_is_a_failed_read(
        self, client: RMakerNeoClient
    ) -> None:
        """Guarded, so the failure is a None and not an AttributeError."""
        client.security_ctx = None

        with patch.object(client, "_ensure_connected", AsyncMock(return_value=True)):
            assert await client.get_property_values() is None
