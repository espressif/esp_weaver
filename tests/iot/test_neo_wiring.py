# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test that a node's protocol reaches every part that has to know it."""

from collections.abc import Generator
import copy
from http.client import BadStatusLine, IncompleteRead, RemoteDisconnected
import threading
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.esp_weaver.iot.client.client import ESPLocalCtrlClient
from custom_components.esp_weaver.iot.client.device_api import ESPWeaverApi
from custom_components.esp_weaver.iot.client.neo_client import RMakerNeoClient
from custom_components.esp_weaver.iot.client.node_reader import read_node
from custom_components.esp_weaver.iot.discovered_device import DiscoveredDevice
from custom_components.esp_weaver.iot.local_ctrl import local_ctrl
from custom_components.esp_weaver.iot.local_ctrl.transport.transport_http import (
    TransportHTTP,
)
from custom_components.esp_weaver.iot.managers.availability_manager import (
    AvailabilityManager,
)
from custom_components.esp_weaver.iot.managers.connection_manager import (
    ConnectionManager,
)
from custom_components.esp_weaver.iot.managers.device_registry import DeviceRegistry
from custom_components.esp_weaver.iot.managers.property_manager import WriteOutcome
from custom_components.esp_weaver.iot.specs.protocols import (
    PROTOCOL_CLASSIC,
    PROTOCOL_NEO,
    LocalProtocol,
)
from custom_components.esp_weaver.profiles.resolver import Resolution, resolve_bindings
from tests.conftest import shipped_registry
from tests.fakes import FakeHost, no_bindings
from tests.iot.neo_fake import NEO_SWITCH, NEO_SWITCH_PARAMS, NeoHttpDevice

NODE = "neo-node-2"
POP = "abcd1234"
HOST = "127.0.0.1"


def _protocols(**by_node: LocalProtocol) -> Any:
    """Return a ``device_protocol`` callback answering from a mapping."""
    return lambda node_id: by_node.get(node_id, PROTOCOL_CLASSIC)


class TestConnectionManager:
    """The client a node gets is the one for the protocol it was set up with."""

    @pytest.mark.parametrize(
        ("protocol", "client_class"),
        [(PROTOCOL_CLASSIC, ESPLocalCtrlClient), (PROTOCOL_NEO, RMakerNeoClient)],
        ids=["classic", "neo"],
    )
    def test_the_protocol_decides_the_client(
        self, protocol: LocalProtocol, client_class: type
    ) -> None:
        """Exactly that class: a Neo client is a classic one by inheritance."""
        manager = ConnectionManager(
            FakeHost(),
            DeviceRegistry(),
            device_auth=lambda node_id: ("the-pop", 1),
            device_protocol=_protocols(node=protocol),
        )

        client = manager._build_client("node", "192.168.1.50", 8080)

        assert type(client) is client_class
        assert client.protocol is protocol
        assert (client.pop, client.security_mode) == ("the-pop", 1)

    def test_no_callback_is_classic(self) -> None:
        """What every caller that predates Neo gets."""
        manager = ConnectionManager(FakeHost(), DeviceRegistry())

        assert type(manager._build_client("node", "192.168.1.50", 8080)) is (
            ESPLocalCtrlClient
        )

    def test_a_neo_client_is_wired_like_any_other(self) -> None:
        """A lost connection is reported to the host whichever client lost it."""
        host = FakeHost()
        manager = ConnectionManager(
            host,
            DeviceRegistry(),
            message_handler_factory=lambda node_id: MagicMock(),
            device_protocol=_protocols(node=PROTOCOL_NEO),
        )

        client = manager._build_client("node", "192.168.1.50", 8080)
        client.mark_connection_error()

        assert host.lost == ["node"]


class TestAvailabilityManager:
    """A node is looked for under the service it advertises."""

    @pytest.fixture
    def info(self) -> Generator[MagicMock]:
        """The service record, found and answering."""
        with patch(
            "custom_components.esp_weaver.iot.managers.availability_manager.AsyncServiceInfo"
        ) as cls:
            cls.return_value.async_request = AsyncMock(return_value=True)
            yield cls

    @staticmethod
    async def _check(manager: AvailabilityManager) -> bool:
        """Run the check with the record's address and the port both good."""
        with (
            patch(
                "custom_components.esp_weaver.iot.managers.availability_manager.ipv4_of",
                return_value="192.168.1.100",
            ),
            patch.object(
                manager, "verify_tcp_connectivity", AsyncMock(return_value=True)
            ),
        ):
            return await manager.check_device_mdns_available("node")

    @pytest.mark.parametrize(
        ("protocol", "service"),
        [
            (PROTOCOL_CLASSIC, "_esp_local_ctrl._tcp.local."),
            (PROTOCOL_NEO, "_esp_rmaker_ctrl._tcp.local."),
        ],
        ids=["classic", "neo"],
    )
    async def test_the_record_asked_for_is_the_protocols(
        self, info: MagicMock, protocol: LocalProtocol, service: str
    ) -> None:
        """Asking for a Neo node's classic record would always find it offline."""
        manager = AvailabilityManager(
            FakeHost(), MagicMock(), device_protocol=_protocols(node=protocol)
        )

        assert await self._check(manager)

        info.assert_called_once_with(service, f"NODE.{service}")

    async def test_no_callback_is_classic(self, info: MagicMock) -> None:
        """A manager built the old way looks where it always did."""
        manager = AvailabilityManager(FakeHost(), MagicMock())

        assert await self._check(manager)

        info.assert_called_once_with(
            "_esp_local_ctrl._tcp.local.", "NODE._esp_local_ctrl._tcp.local."
        )


class TestApi:
    """The API is told each node's protocol and passes it down."""

    def test_the_protocol_comes_from_the_callback(self) -> None:
        """Per node, so one API can hold both kinds."""
        api = ESPWeaverApi(
            FakeHost(),
            resolve_bindings=no_bindings,
            device_protocol=_protocols(neo=PROTOCOL_NEO),
        )

        assert api.protocol_of("neo") is PROTOCOL_NEO
        assert api.protocol_of("classic") is PROTOCOL_CLASSIC

    def test_without_a_callback_every_node_is_classic(self) -> None:
        """An API built before Neo was known of behaves as it did."""
        api = ESPWeaverApi(FakeHost(), resolve_bindings=no_bindings)

        assert api.protocol_of("anything") is PROTOCOL_CLASSIC

    def test_the_managers_ask_the_api(self) -> None:
        """One answer for the client that is built and the record looked for."""
        api = ESPWeaverApi(
            FakeHost(),
            resolve_bindings=no_bindings,
            device_protocol=_protocols(neo=PROTOCOL_NEO),
        )

        assert type(api._connection._build_client("neo", "192.168.1.50", 8080)) is (
            RMakerNeoClient
        )
        assert type(api._connection._build_client("other", "192.168.1.51", 8080)) is (
            ESPLocalCtrlClient
        )

    async def test_devices_already_set_up_are_followed_on_both_services(self) -> None:
        """One browser for the lot, so a Neo node that moves is found again."""
        host = FakeHost()
        api = ESPWeaverApi(host, resolve_bindings=no_bindings)

        with patch(
            "custom_components.esp_weaver.iot.client.device_api.ServiceBrowser"
        ) as browser:
            await api.start_services()

        assert browser.call_args.args[1] == [
            "_esp_local_ctrl._tcp.local.",
            "_esp_rmaker_ctrl._tcp.local.",
        ]


class TestNodeReader:
    """The setup flow's one-off read uses the client for what was discovered."""

    @pytest.mark.parametrize(
        ("protocol", "used", "unused"),
        [
            (PROTOCOL_CLASSIC, "ESPLocalCtrlClient", "RMakerNeoClient"),
            (PROTOCOL_NEO, "RMakerNeoClient", "ESPLocalCtrlClient"),
        ],
        ids=["classic", "neo"],
    )
    async def test_the_discovered_protocol_decides_the_client(
        self, protocol: LocalProtocol, used: str, unused: str
    ) -> None:
        """Told by the mDNS service, before the user has typed anything."""
        module = "custom_components.esp_weaver.iot.client.node_reader"
        device = DiscoveredDevice(
            ip="192.168.1.50",
            node_id="node",
            protocol=protocol,
            security_version=1,
            pop="the-pop",
        )
        with (
            patch(f"{module}.{used}") as right,
            patch(f"{module}.{unused}") as wrong,
        ):
            client = right.return_value
            client.connect = AsyncMock(return_value=True)
            client.disconnect = AsyncMock()
            client.get_property_values = AsyncMock(
                return_value=[
                    {"name": "config", "value": {"devices": []}},
                    {"name": "params", "value": {}},
                ]
            )

            assert await read_node(device) == ({"devices": []}, {})

        right.assert_called_once()
        wrong.assert_not_called()


class TestTransport:
    """What the Neo client needed of the HTTP transport."""

    @pytest.fixture
    def transport(self) -> Generator[Any]:
        """A transport whose connection is a stand-in, its socket open."""
        with patch(
            "custom_components.esp_weaver.iot.local_ctrl.transport.transport_http.HTTPConnection"
        ):
            yield TransportHTTP("192.168.1.50:8080")

    def test_the_timeout_applies_to_the_socket_and_those_after_it(
        self, transport: Any
    ) -> None:
        """One request may wait this long, on this socket or a reopened one."""
        sock = transport.conn.sock

        transport.set_timeout(5.0)

        assert transport.conn.timeout == 5.0
        sock.settimeout.assert_called_once_with(5.0)

    def test_the_timeout_with_no_socket_open(self, transport: Any) -> None:
        """http.client closed it; the connection keeps the timeout for the next."""
        transport.conn.sock = None

        transport.set_timeout(5.0)

        assert transport.conn.timeout == 5.0

    def test_a_socket_already_closing_does_not_raise(self, transport: Any) -> None:
        """A timeout that cannot be set is not what the caller came for."""
        transport.conn.sock.settimeout.side_effect = OSError("bad descriptor")

        transport.set_timeout(5.0)

        assert transport.conn.timeout == 5.0

    def test_the_timeout_on_a_closed_transport_is_nothing(self, transport: Any) -> None:
        """Closed is closed; no connection is conjured to hold a timeout."""
        transport.close()

        transport.set_timeout(5.0)

        assert transport.conn is None

    def test_the_health_check_does_not_wait_for_a_request_in_flight(
        self, transport: Any
    ) -> None:
        """A request holds the lock until the device answers; the event loop must not."""
        transport.conn.sock.fileno.return_value = 7
        transport.conn.sock.getsockopt.return_value = 0
        asked = threading.Event()
        answer = threading.Event()

        def silent_device() -> MagicMock:
            asked.set()
            assert answer.wait(5)
            return self._answer()

        transport.conn.getresponse.side_effect = silent_device
        request = threading.Thread(
            target=transport._send_post_request, args=("/get_params", b"")
        )
        request.start()
        try:
            assert asked.wait(5)

            started = time.monotonic()
            healthy = transport.is_socket_healthy()
            waited = time.monotonic() - started
        finally:
            answer.set()
            request.join(5)

        # In use is taken as healthy, and said at once.
        assert healthy is True
        assert waited < 1
        # With the request over, the socket itself is looked at again.
        transport.conn.sock.getsockopt.return_value = 104
        assert transport.is_socket_healthy() is False

    @staticmethod
    def _answer(status: int = 200, body: bytes = b"ok") -> MagicMock:
        answer = MagicMock()
        answer.status = status
        answer.read.return_value = body
        answer.getheaders.return_value = [("Set-Cookie", "session=7")]
        return answer

    @pytest.mark.parametrize(
        "closed",
        [
            BrokenPipeError(32, "Broken pipe"),
            ConnectionResetError(104, "Connection reset by peer"),
            RemoteDisconnected("Remote end closed connection without response"),
        ],
        ids=["on-send", "on-read", "no-answer"],
    )
    def test_a_connection_the_device_closed_is_reopened_once(
        self, transport: Any, closed: Exception
    ) -> None:
        """Found closed by using it; the request goes again on a new one."""
        transport.conn.getresponse.side_effect = [closed, self._answer()]

        assert transport._send_post_request("/get_params", b"x") == "ok"

        transport.conn.close.assert_called_once()
        assert transport.conn.request.call_count == 2
        assert transport.headers["Cookie"] == "session=7"

    def test_a_connection_closed_again_is_a_failed_request(
        self, transport: Any
    ) -> None:
        """Once is a closed connection; twice is a device that is not there."""
        transport.conn.getresponse.side_effect = ConnectionResetError(104, "reset")

        with pytest.raises(RuntimeError, match="Connection Failure"):
            transport._send_post_request("/get_params", b"x")

        assert transport.conn.request.call_count == 2

    def test_a_device_that_does_not_answer_is_not_asked_again(
        self, transport: Any
    ) -> None:
        """A timeout is waited out once, not twice."""
        transport.conn.getresponse.side_effect = TimeoutError("timed out")

        with pytest.raises(RuntimeError, match="Connection Failure"):
            transport._send_post_request("/get_params", b"x")

        assert transport.conn.request.call_count == 1
        transport.conn.close.assert_not_called()

    def test_an_error_status_is_not_asked_again(self, transport: Any) -> None:
        """The device answered; the answer is no."""
        transport.conn.getresponse.return_value = self._answer(500, b"")

        with pytest.raises(RuntimeError, match="error code 500"):
            transport._send_post_request("/get_params", b"x")

        assert transport.conn.request.call_count == 1

    @pytest.mark.parametrize(
        "failure",
        [BadStatusLine("garbage"), IncompleteRead(b"half"), OSError("reset")],
        ids=["status-line", "truncated", "socket"],
    )
    def test_a_broken_answer_is_a_failed_request(
        self, transport: Any, failure: Exception
    ) -> None:
        """Every caller expects RuntimeError; http.client's own are not OSError."""
        transport.conn.getresponse.side_effect = failure

        with pytest.raises(RuntimeError, match="Connection Failure"):
            transport._send_post_request("/rmaker_local_ctrl/get_params", b"")


class TestLocalCtrlEndpoints:
    """The handshake helpers take the endpoints; classic is the default."""

    @staticmethod
    def _transport(answer: str) -> MagicMock:
        transport = MagicMock()
        transport.send_data = AsyncMock(return_value=answer)
        return transport

    async def test_the_version_is_read_from_the_classic_endpoint_by_default(
        self,
    ) -> None:
        """Callers that name no endpoint get the one there always was."""
        transport = self._transport('{"local_ctrl": {"sec_ver": 1}}')

        assert await local_ctrl.version_info(transport) == {"sec_ver": 1}
        assert transport.send_data.await_args.args[0] == "esp_local_ctrl/version"

    async def test_the_version_is_read_from_the_endpoint_named(self) -> None:
        """Neo's document sits elsewhere and under another key."""
        transport = self._transport(
            '{"rmaker_local_ctrl": {"sec_ver": 2, "sec_patch_ver": 1}}'
        )

        info = await local_ctrl.version_info(
            transport, "rmaker_local_ctrl/version", "rmaker_local_ctrl"
        )
        patch_version = await local_ctrl.get_sec_patch_ver(
            transport, "rmaker_local_ctrl/version", "rmaker_local_ctrl"
        )

        assert info == {"sec_ver": 2, "sec_patch_ver": 1}
        assert patch_version == 1
        assert transport.send_data.await_args.args[0] == "rmaker_local_ctrl/version"

    async def test_a_document_under_the_other_key_states_nothing(self) -> None:
        """A classic answer is not read as a Neo one, nor the reverse."""
        transport = self._transport('{"local_ctrl": {"sec_ver": 1}}')

        info = await local_ctrl.version_info(
            transport, "rmaker_local_ctrl/version", "rmaker_local_ctrl"
        )

        assert not info


@pytest.mark.usefixtures("socket_enabled")
class TestANeoNodeThroughTheApi:
    """Register, discover, read and write, with only the node itself faked."""

    @pytest.fixture
    def device(self) -> Generator[NeoHttpDevice]:
        """A Neo switch on a loopback port, speaking the real wire protocol."""
        device = NeoHttpDevice(
            copy.deepcopy(NEO_SWITCH), copy.deepcopy(NEO_SWITCH_PARAMS), pop=POP
        )
        device.start()
        yield device
        device.stop()

    @pytest.fixture
    def reports(self) -> list[tuple[str, dict[str, Any]]]:
        """Every params payload handed to the entities."""
        return []

    @pytest.fixture
    def host(self) -> FakeHost:
        """The host, with the node set up."""
        host = FakeHost()
        host.configured = {NODE}
        return host

    @pytest.fixture
    async def api(
        self, host: FakeHost, reports: list[tuple[str, dict[str, Any]]]
    ) -> Any:
        """An API resolving against the profiles the integration ships."""
        registry = shipped_registry()

        async def resolve(
            node_id: str, config: dict[str, Any], params: dict[str, Any]
        ) -> list[Any]:
            return resolve_bindings(node_id, config, params, registry, Resolution())

        api = ESPWeaverApi(
            host,
            resolve_bindings=resolve,
            event_dispatcher=lambda node_id, params: reports.append((node_id, params)),
            device_auth=lambda node_id: (POP, 1),
            device_protocol=_protocols(**{NODE: PROTOCOL_NEO}),
        )
        yield api
        await api.cleanup()

    async def test_a_registered_node_announces_its_entities(
        self, api: ESPWeaverApi, host: FakeHost, device: NeoHttpDevice
    ) -> None:
        """The shipped switch profile fits the firmware's switch example."""
        assert await api.register_device(NODE, HOST, device.port)

        announced = {
            (binding.platform, binding.key): binding for binding, _ in host.discovered
        }
        assert ("switch", "switch") in announced
        assert ("button", "reboot") in announced
        assert ("button", "factory_reset") in announced
        assert ("button", "network_reset") in announced
        # Entities write by the name the node knows the device by: Neo's id.
        assert announced["switch", "switch"].device_name == "Switch"
        assert type(api.registry.get_client(NODE)) is RMakerNeoClient
        assert device.handshakes == 1

    async def test_a_write_reaches_the_node_and_is_echoed(
        self,
        api: ESPWeaverApi,
        device: NeoHttpDevice,
        reports: list[tuple[str, dict[str, Any]]],
    ) -> None:
        """Neo sends no report of its own, so the echo is what updates the entity."""
        await api.register_device(NODE, HOST, device.port)
        reports.clear()

        outcome = await api.set_params(NODE, {"Switch": {"Power": True}})

        assert outcome is WriteOutcome.ACCEPTED
        assert device.firmware.params["Switch"]["Power"] is True
        assert reports == [(NODE, {"Switch": {"Power": True}})]

    async def test_a_write_the_node_refuses_is_refused(
        self,
        api: ESPWeaverApi,
        device: NeoHttpDevice,
        reports: list[tuple[str, dict[str, Any]]],
    ) -> None:
        """Not retried and not echoed: the node heard it and said no."""
        await api.register_device(NODE, HOST, device.port)
        reports.clear()
        device.firmware.refuse_writes = True

        outcome = await api.set_params(NODE, {"Switch": {"Power": True}})

        assert outcome is WriteOutcome.REFUSED
        assert reports == []
        assert device.handshakes == 1

    async def test_a_write_after_the_node_restarted_is_carried_by_a_reconnect(
        self, api: ESPWeaverApi, device: NeoHttpDevice
    ) -> None:
        """The stale session fails once; the write is not lost with it."""
        await api.register_device(NODE, HOST, device.port)
        device.restart_session()

        outcome = await api.set_params(NODE, {"Switch": {"Power": True}})

        assert outcome is WriteOutcome.ACCEPTED
        assert device.firmware.params["Switch"]["Power"] is True
        assert device.handshakes == 2

    async def test_a_poll_reads_what_changed_on_the_node(
        self, api: ESPWeaverApi, device: NeoHttpDevice
    ) -> None:
        """A change made elsewhere is seen at the next read, there being no push."""
        await api.register_device(NODE, HOST, device.port)
        device.firmware.params["Switch"]["Power"] = True

        properties = await api.read_properties(NODE)

        assert properties is not None
        assert properties[1]["value"]["Switch"]["Power"] is True

    async def test_a_node_switched_off_is_unreachable(
        self, api: ESPWeaverApi, device: NeoHttpDevice, host: FakeHost
    ) -> None:
        """The write is not reported as refused, and the host hears of the loss."""
        await api.register_device(NODE, HOST, device.port)
        device.stop()

        outcome = await api.set_params(NODE, {"Switch": {"Power": True}})

        assert outcome is WriteOutcome.UNREACHABLE
        assert NODE in host.lost
