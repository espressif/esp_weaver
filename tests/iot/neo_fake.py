# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""A RainMaker Neo node to test against, at three depths.

- ``NeoFirmware``: the three endpoint handlers as the firmware has them
  (``local_ctrl_endpoints.c``), working on plaintext.
- ``NeoTransport``: those handlers behind the transport interface.
- ``NeoHttpDevice``: a node on the network, an HTTP server speaking protocomm
  security 1 and keeping one session by cookie.
"""

from __future__ import annotations

import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from google.protobuf.message import DecodeError

from custom_components.esp_weaver.iot.local_ctrl.protocol import (
    rmaker_local_ctrl_pb2,
    sec1_pb2 as _sec1_pb2,
    session_pb2 as _session_pb2,
)
from custom_components.esp_weaver.iot.local_ctrl.security.security import Security
from custom_components.esp_weaver.iot.local_ctrl.transport import Transport

# The generated modules build their classes at import, which a type checker
# cannot see into.
pb: Any = rmaker_local_ctrl_pb2
sec1_pb2: Any = _sec1_pb2
session_pb2: Any = _session_pb2

# LOCAL_CTRL_DATA_FRAGMENT_SIZE
FRAGMENT_SIZE = 200

_ABSENT: Any = object()

GET_ENDPOINTS = {"get_params": pb.TypeParams, "get_config": pb.TypeConfig}
VERSION_ENDPOINT = "rmaker_local_ctrl/version"
SESSION_ENDPOINT = "rmaker_local_ctrl/session"


# A light as Neo firmware writes its node config (dm_node.c, node_config.c):
# wrapped in ``config``, everything identified by ``id``.
NEO_LIGHT: dict[str, Any] = {
    "node_id": "neo-node-1",
    "config": {
        "data_model": "default",
        "info": {
            "name": "Light",
            "fw_version": "1.0",
            "type": "Lightbulb",
            "model": "light",
        },
        "attributes": [{"name": "serial", "value": "42"}],
        "devices": [
            {
                "id": "Light",
                "type": "esp.device.lightbulb",
                "primary": "Power",
                "params": [
                    {
                        "id": "Name",
                        "type": "esp.param.name",
                        "data_type": "string",
                        "properties": ["read", "write"],
                    },
                    {
                        "id": "Power",
                        "type": "esp.param.power",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                        "ui_type": "esp.ui.toggle",
                    },
                    {
                        "id": "Light Mode",
                        "type": "esp.param.light-mode",
                        "data_type": "int",
                        "properties": ["read", "write"],
                        "bounds": {"min": 1, "max": 2, "step": 1},
                        "valid_values": [
                            {"value": 1, "label": "HSV"},
                            {"value": 2, "label": "CCT"},
                        ],
                    },
                    {
                        "id": "Effect",
                        "data_type": "string",
                        "properties": ["read", "write"],
                        "valid_values": [
                            {"value": "none", "label": "None"},
                            {"value": "rainbow", "label": "Rainbow"},
                        ],
                    },
                ],
            }
        ],
        "services": [
            {
                "id": "System",
                "type": "esp.service.system",
                "params": [
                    {
                        "id": "Reboot",
                        "type": "esp.param.reboot",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    }
                ],
            }
        ],
    },
}

# The switch example of the firmware repository (examples/switch), as its node
# config comes out: a name and the power, the power primary.
NEO_SWITCH: dict[str, Any] = {
    "node_id": "neo-node-2",
    "config": {
        "data_model": "default",
        "info": {
            "name": "Switch",
            "fw_version": "1.0",
            "type": "Switch",
            "model": "switch",
        },
        "devices": [
            {
                "id": "Switch",
                "type": "esp.device.switch",
                "primary": "Power",
                "params": [
                    {
                        "id": "Name",
                        "type": "esp.param.name",
                        "data_type": "string",
                        "properties": ["read", "write", "persist"],
                    },
                    {
                        "id": "Power",
                        "type": "esp.param.power",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                        "ui_type": "esp.ui.toggle",
                    },
                ],
            }
        ],
        "services": [
            {
                "id": "System",
                "type": "esp.service.system",
                "params": [
                    {
                        "id": "Reboot",
                        "type": "esp.param.reboot",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                    {
                        "id": "Network-Reset",
                        "type": "esp.param.network-reset",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                    {
                        "id": "Factory-Reset",
                        "type": "esp.param.factory-reset",
                        "data_type": "bool",
                        "properties": ["read", "write"],
                    },
                ],
            }
        ],
    },
}
NEO_SWITCH_PARAMS: dict[str, Any] = {
    "Switch": {"Name": "Switch", "Power": False},
    "System": {"Reboot": False, "Network-Reset": False, "Factory-Reset": False},
}

# What the same light answers ``get_params`` with: keyed by the same ids.
NEO_LIGHT_PARAMS: dict[str, Any] = {
    "Light": {"Name": "Light", "Power": True, "Light Mode": 1, "Effect": "none"},
    "System": {"Reboot": False},
}


class NeoFirmware:
    """The endpoint handlers of a Neo node, over a config and params it holds."""

    def __init__(self, config: dict[str, Any], params: dict[str, Any]) -> None:
        """Start as a node that has just booted, with nothing being read."""
        self.config = config
        self.params = params
        # __ep_data: the document being served, and which one it is.
        self._document: bytes | None = None
        self._document_type: int | None = None
        # Every request the handlers saw, as ``(endpoint, offset)`` for a read
        # and ``(endpoint, payload)`` for a write.
        self.requests: list[tuple[str, Any]] = []
        # Set to make the next write answer as a node that could not apply it.
        self.refuse_writes = False

    def handle(self, endpoint: str, body: bytes) -> bytes:
        """Answer one request, as the handler registered for the endpoint would.

        Raises:
            KeyError: Nothing is registered under ``endpoint``, which the HTTP
                server answers 404 for.
            ValueError: The body is not what the handler unpacks, which the
                server answers 500 for.
        """
        if endpoint == "set_params":
            return self._set_params(body)
        return self._get_data(endpoint, GET_ENDPOINTS[endpoint], body)

    def _get_data(self, endpoint: str, data_type: int, body: bytes) -> bytes:
        """``__get_data_handler``."""
        request = pb.RMakerLocalCtrlPayload()
        try:
            request.ParseFromString(body)
        except DecodeError as err:
            raise ValueError("Failed to unpack message") from err

        response = pb.RMakerLocalCtrlPayload()
        response.msg = pb.TypeRespGetData
        answer = response.respGetData
        answer.Buf.SetInParent()

        offset = 0
        if request.HasField("cmdGetData"):
            if request.cmdGetData.DataType != data_type:
                answer.Status = pb.InvalidParam
                return response.SerializeToString()
            offset = request.cmdGetData.Offset
        self.requests.append((endpoint, offset))

        if offset == 0:
            source = self.params if data_type == pb.TypeParams else self.config
            # Bytes are served as they are: what firmware that built its own
            # JSON, and got it wrong, sends.
            self._document = (
                source if isinstance(source, bytes) else json.dumps(source).encode()
            )
            self._document_type = data_type

        if self._document is None or self._document_type != data_type:
            answer.Status = pb.Fail
            return response.SerializeToString()
        if offset > len(self._document):
            answer.Status = pb.InvalidParam
            return response.SerializeToString()

        fragment = self._document[offset : offset + FRAGMENT_SIZE]
        answer.Status = pb.Success
        answer.Buf.Offset = offset
        answer.Buf.Payload = fragment
        answer.Buf.TotalLen = len(self._document)
        if offset + len(fragment) >= len(self._document):
            self._document = None
            self._document_type = None
        return response.SerializeToString()

    def _set_params(self, body: bytes) -> bytes:
        """``esp_rmaker_local_ctrl_set_params_ep_handler``.

        As the firmware answers: "fail" only for a body that is not JSON;
        anything it cannot apply is left out and still answered "success".
        """
        try:
            update = json.loads(body.decode())
        except ValueError:
            update = None
            parsed = False
        else:
            parsed = True
        self.requests.append(("set_params", update))

        if not body:
            return b'{"status":"fail","description":"invalid request"}'
        if self.refuse_writes or not parsed:
            return b'{"status":"fail","description":"failed to set params"}'

        if isinstance(update, dict):
            for device, values in update.items():
                if device not in self.params or not isinstance(values, dict):
                    continue
                for param, value in values.items():
                    if self._takes(device, param, value):
                        self.params[device][param] = value
        return b'{"status":"success"}'

    def _takes(self, device: str, param: str, value: Any) -> bool:
        """Say whether the node would apply this value to this param."""
        current = self.params[device].get(param, _ABSENT)
        if current is _ABSENT or type(value) is not type(current):
            return False
        bounds = self._bounds(device, param)
        return bounds is None or bounds["min"] <= value <= bounds["max"]

    def _bounds(self, device: str, param: str) -> dict[str, Any] | None:
        """Return the bounds the node config declares for a param, if any."""
        model = self.config.get("config", self.config)
        for block in (*model.get("devices", ()), *model.get("services", ())):
            if block.get("id") != device:
                continue
            for declared in block.get("params", ()):
                if declared.get("id") == param:
                    bounds: dict[str, Any] | None = declared.get("bounds")
                    return bounds
        return None


class PlainSecurity(Security):
    """A session that encrypts nothing, so a test reads what was sent."""

    def __init__(self) -> None:
        """Start with no handshake to run."""
        super().__init__(None)

    def encrypt_data(self, data: bytes) -> bytes:
        """Return the data as it is."""
        return data

    def decrypt_data(self, data: bytes) -> bytes:
        """Return the data as it is."""
        return data


class NeoTransport(Transport):
    """The firmware's handlers behind the transport interface, without a socket."""

    def __init__(self, firmware: NeoFirmware) -> None:
        """Carry requests straight to the handlers."""
        self.firmware = firmware
        self.timeout: float | None = None
        self.closed = False
        # Set to an exception to have the next request fail with it.
        self.failure: Exception | None = None
        # Set to answer the next request with these bytes, whatever was asked.
        self.canned: bytes | None = None

    async def send_data(self, ep_name: str, data: str | bytes) -> str:
        """Hand the body to the endpoint's handler and return what it answers."""
        if self.failure is not None:
            failure, self.failure = self.failure, None
            raise failure
        if self.canned is not None:
            canned, self.canned = self.canned, None
            return canned.decode("latin-1")
        body = data.encode("latin-1") if isinstance(data, str) else data
        return self.firmware.handle(ep_name, body).decode("latin-1")

    async def send_data_no_response(self, ep_name: str, data: str | bytes) -> None:
        """Never used: a Neo node is asked and answers."""
        raise AssertionError("a Neo client waits for every answer")

    def set_timeout(self, timeout: float) -> None:
        """Record the timeout asked for."""
        self.timeout = timeout

    def close(self) -> None:
        """Record that the connection was released."""
        self.closed = True


class _Session:
    """One protocomm security 1 session: the keys, then the shared key stream."""

    def __init__(self, pop: str) -> None:
        """Start before any key has been exchanged."""
        self._pop = pop.encode()
        self._private = X25519PrivateKey.generate()
        self.public = self._private.public_key().public_bytes(
            encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
        )
        self._client_public = b""
        # One AES-CTR stream for both directions, as security 1 at patch
        # version 0 runs it: each side's next byte continues the other's.
        self._stream: Any = None
        self.established = False

    def handshake(self, request: Any) -> bytes:
        """Answer one step of the handshake, given as a parsed ``SessionData``."""
        response = session_pb2.SessionData()
        response.sec_ver = session_pb2.SecScheme1

        if request.sec1.msg == sec1_pb2.Session_Command0:
            self._client_public = request.sec1.sc0.client_pubkey
            random = b"\x07" * 16
            key = self._private.exchange(
                X25519PublicKey.from_public_bytes(self._client_public)
            )
            if self._pop:
                digest = hashlib.sha256(self._pop).digest()
                key = bytes(a ^ b for a, b in zip(key, digest, strict=True))
            self._stream = Cipher(algorithms.AES(key), modes.CTR(random)).encryptor()
            response.sec1.msg = sec1_pb2.Session_Response0
            response.sec1.sr0.device_pubkey = self.public
            response.sec1.sr0.device_random = random
            return response.SerializeToString()

        # Session_Command1: the client proves it derived the same key by
        # sending the device's public key encrypted under it. A wrong PoP is a
        # wrong key, and what arrives is not that public key.
        proof = self._stream.update(request.sec1.sc1.client_verify_data)
        if proof != self.public:
            raise ValueError("Key mismatch. Close connection")
        response.sec1.msg = sec1_pb2.Session_Response1
        response.sec1.sr1.device_verify_data = self._stream.update(self._client_public)
        self.established = True
        return response.SerializeToString()

    def crypt(self, data: bytes) -> bytes:
        """Run data through the key stream; the same for either direction."""
        return bytes(self._stream.update(data))


class NeoHttpDevice:
    """A Neo node on the loopback interface, behind real HTTP and real security 1."""

    def __init__(
        self,
        config: dict[str, Any],
        params: dict[str, Any],
        pop: str = "abcd1234",
        *,
        keep_alive: bool = True,
    ) -> None:
        """Bind a server to a free port; ``start`` begins answering on it.

        ``keep_alive`` off is the firmware's POSIX build, which closes the
        connection after every answer without saying so.
        """
        self.firmware = NeoFirmware(config, params)
        self.pop = pop
        self.keep_alive = keep_alive
        # Connections accepted, which with keep-alive is one per client.
        self.connections = 0
        # Handshakes begun, which is how many sessions clients have opened.
        self.handshakes = 0
        self._session: _Session | None = None
        self._session_id = 0
        self._lock = threading.Lock()
        # Connections clients hold open, so that stopping can end them too.
        self._connections: set[socket.socket] = set()
        self._stopped = False
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        """The port the node answers on."""
        return self._server.server_address[1]

    def start(self) -> None:
        """Begin answering."""
        self._thread.start()

    def stop(self) -> None:
        """Stop answering, as a node switched off: the port and every connection."""
        if self._stopped:
            return
        self._stopped = True
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
        with self._lock:
            connections = list(self._connections)
        for connection in connections:
            # A keep-alive connection outlives the listening socket unless it
            # is ended as well.
            with contextlib.suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)

    def restart_session(self) -> None:
        """Forget the session, as a node does when it reboots.

        The next one gets an id of its own, so the cookie a client still
        holds names no session.
        """
        with self._lock:
            self._session = None

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        """Return the request handler bound to this device."""
        device = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                """Keep the test log free of access lines."""

            def setup(self) -> None:
                """Remember the connection for as long as it is open."""
                super().setup()
                with device._lock:
                    device._connections.add(self.connection)
                    device.connections += 1

            def finish(self) -> None:
                """Forget the connection once the client or the node ended it."""
                with device._lock:
                    device._connections.discard(self.connection)
                with contextlib.suppress(OSError):
                    super().finish()

            def do_POST(self) -> None:
                """Answer one protocomm request."""
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                with device._lock:
                    status, answer, cookie = device._answer(
                        self.path.lstrip("/"), body, self.headers.get("Cookie")
                    )
                self.send_response(status)
                if cookie:
                    self.send_header("Set-Cookie", cookie)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)
                if not device.keep_alive:
                    self.close_connection = True

        return Handler

    def _answer(
        self, endpoint: str, body: bytes, cookie: str | None
    ) -> tuple[int, bytes, str | None]:
        """``common_post_handler``: find or start the session, then dispatch."""
        set_cookie = None
        if self._session is None or cookie != f"session={self._session_id}":
            # Not the session in progress: the old one is closed and a new one
            # started, which is what one client arriving does to another.
            self._session_id += 1
            self._session = _Session(self.pop)
            set_cookie = f"session={self._session_id}"
        session = self._session

        try:
            if endpoint == VERSION_ENDPOINT:
                answer = json.dumps(
                    {
                        "rmaker_local_ctrl": {
                            "ver": "v1.0",
                            "sec_ver": 1,
                            "sec_patch_ver": 0,
                            "cap": ["get_params", "set_params", "get_config"],
                        }
                    }
                ).encode()
            elif endpoint == SESSION_ENDPOINT:
                request = session_pb2.SessionData()
                request.ParseFromString(body)
                if request.sec1.msg == sec1_pb2.Session_Command0:
                    self.handshakes += 1
                answer = session.handshake(request)
            elif not session.established:
                # Data sent before any handshake cannot be decrypted.
                return 500, b"", set_cookie
            else:
                answer = session.crypt(
                    self.firmware.handle(endpoint, session.crypt(body))
                )
        except KeyError:
            return 404, b"", set_cookie
        except (ValueError, DecodeError):
            return 500, b"", set_cookie
        return 200, answer, set_cookie
