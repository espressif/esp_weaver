# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""One connection to one RainMaker Neo device, over its local control endpoints.

The connection and the handshake are the classic client's. What differs:

- one endpoint per operation (``get_config``, ``get_params``, ``set_params``);
- the device never reports on its own, so changes are seen at the next poll;
- a document is fetched fragment by fragment.

What is read is handed up as the two classic properties, in the classic shape.
"""

import json
import logging
import time
from typing import TYPE_CHECKING, Any, Final

from cryptography.exceptions import InvalidTag
from google.protobuf.message import DecodeError

from ..local_ctrl import rmaker_ctrl_codec as codec
from ..local_ctrl.const import QUERY_TIMEOUT
from ..parsers.neo_node import classic_node_config
from ..specs.device_specs import CONFIG_PROPERTY_NAMES, PARAMS_PROPERTY_INDEX
from ..specs.keys import KEY_NAME, KEY_PARAMS, KEY_VALUE
from ..specs.protocols import PROTOCOL_NEO, LocalProtocol
from .client import ESPLocalCtrlClient
from .client_utils import convert_values_to_esp_format

if TYPE_CHECKING:
    from ..local_ctrl.transport import Transport

_LOGGER = logging.getLogger(__name__)

# The name the node config goes up under: the first the parser looks for.
CONFIG_PROPERTY_NAME: Final[str] = CONFIG_PROPERTY_NAMES[0]

# A node config runs to a few kilobytes; a device announcing far more is not
# followed to the end.
MAX_DOCUMENT_SIZE: Final[int] = 1024 * 1024

# How long one document may take to arrive, in seconds. Writes wait behind a
# read, so a device still handing out fragments after this is given up on.
DOCUMENT_TIMEOUT: Final[float] = 30.0

# What a request can fail with: the transport (RuntimeError, OSError), an
# unexpected answer (ValueError), or one that does not decrypt because the
# device has started another session (DecodeError on sec1, InvalidTag on sec2).
_REQUEST_ERRORS: Final = (OSError, RuntimeError, ValueError, DecodeError, InvalidTag)


def _json_object(endpoint: str, document: bytes) -> dict[str, Any]:
    """Read a document the device sent as the JSON object it has to be.

    Raises:
        ValueError: It is not JSON, or not an object.
    """
    # json.JSONDecodeError and UnicodeDecodeError are both ValueError.
    decoded = json.loads(document.decode("utf-8"))
    if isinstance(decoded, dict):
        return decoded
    raise ValueError(f"{endpoint} document is not a JSON object")


def _params_value(document: bytes) -> dict[str, Any] | bytes:
    """Return the params document parsed, or as it came if it is not JSON.

    Text that is not JSON is handed on for the poll to name the fault.

    Raises:
        ValueError: It is JSON, but not an object.
    """
    try:
        return _json_object(codec.ENDPOINT_GET_PARAMS, document)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return document


class RMakerNeoClient(ESPLocalCtrlClient):
    """RainMaker Neo local control client, interchangeable with the classic one."""

    protocol: LocalProtocol = PROTOCOL_NEO

    def _hand_over_transport(self, transport: "Transport") -> None:
        """Keep the transport asking and answering, with a shorter wait.

        Each request waits for its own answer, so a silent device should be
        noticed in seconds.
        """
        transport.set_timeout(QUERY_TIMEOUT)

    async def _start_message_listener(self) -> None:
        """Start nothing: a Neo node sends only answers, and each is awaited."""

    async def is_connected(self) -> bool:
        """Check if the session can still be used.

        The session belongs to the cookie, not the socket: no socket is not a
        lost connection, a socket in error is.
        """
        if self._connection_error or not self.has_session:
            return False

        transport = self.transport
        if transport is None:
            return False
        try:
            return transport.socket() is None or transport.is_socket_healthy()
        except OSError:
            return False

    async def get_property_values(self) -> list[dict[str, Any]] | None:
        """Read the node config and the params, as the two classic properties.

        Returns:
            ``config`` then ``params``, or None if the device could not be
            asked; the connection is then marked bad.
        """
        async with self._control_lock:
            if not await self._ensure_connected():
                return None
            try:
                config = _json_object(
                    codec.ENDPOINT_GET_CONFIG,
                    await self._read_document(codec.ENDPOINT_GET_CONFIG),
                )
                params = _params_value(
                    await self._read_document(codec.ENDPOINT_GET_PARAMS)
                )
            except _REQUEST_ERRORS as err:
                _LOGGER.error(
                    "Failed to read node %s over local control: %s", self.node_id, err
                )
                self.mark_connection_error()
                return None

        # In the order the classic properties come: the object model first,
        # the values second, which is where a write expects to find them.
        return [
            {KEY_NAME: CONFIG_PROPERTY_NAME, KEY_VALUE: classic_node_config(config)},
            {KEY_NAME: KEY_PARAMS, KEY_VALUE: params},
        ]

    async def _read_document(self, endpoint: str) -> bytes:
        """Pull one document from the device, fragment by fragment.

        The caller holds the control lock: the device keeps one document for
        one reader.

        Raises:
            RuntimeError: The device could not be asked, refused, answered
                out of step, or took too long over the whole document.
        """
        transport, security_ctx = self.transport, self.security_ctx
        if transport is None or security_ctx is None:
            raise RuntimeError("no session")

        document = bytearray()
        # Each request has its own timeout; this one is for all of them
        # together, so that small fragments cannot add up without limit.
        deadline = time.monotonic() + DOCUMENT_TIMEOUT
        while True:
            offset = len(document)
            response = await transport.send_data(
                endpoint, codec.get_data_request(security_ctx, endpoint, offset)
            )
            fragment = codec.parse_data_response(security_ctx, response)
            if not fragment.ok:
                raise RuntimeError(f"{endpoint} answered {fragment.status_name}")
            if fragment.offset != offset:
                raise RuntimeError(
                    f"{endpoint} answered offset {fragment.offset}, asked {offset}"
                )
            if fragment.total_len > MAX_DOCUMENT_SIZE:
                raise RuntimeError(
                    f"{endpoint} announces {fragment.total_len} bytes, too many"
                )
            document.extend(fragment.payload)
            # An empty fragment ends the read as well: the device has no more
            # to give, and asking again for the same offset would not end.
            if len(document) >= fragment.total_len or not fragment.payload:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"{endpoint} took more than {DOCUMENT_TIMEOUT:g} s: "
                    f"{len(document)} of {fragment.total_len} bytes read"
                )

        return bytes(document)

    async def set_property_values(self, indices: list[int], values: list[Any]) -> bool:
        """Write the params property, ``{device: {param: value}}``.

        Returns:
            True if the device accepted. False if it refused, or if it could
            not be asked; the connection is then marked bad.
        """
        async with self._control_lock:
            if self._connection_error:
                return False

            transport, security_ctx = self.transport, self.security_ctx
            if (
                transport is None
                or security_ctx is None
                or not self.session_established
            ):
                return False

            params = dict(zip(indices, values, strict=False)).get(PARAMS_PROPERTY_INDEX)
            if params is None:
                _LOGGER.warning(
                    "Nothing to write to %s: only params can be set", self.node_id
                )
                return False
            body = convert_values_to_esp_format([params])[0]

            try:
                response = await transport.send_data(
                    codec.ENDPOINT_SET_PARAMS,
                    codec.set_params_request(security_ctx, body),
                )
                accepted, description = codec.parse_set_params_response(
                    security_ctx, response
                )
            except _REQUEST_ERRORS as err:
                _LOGGER.error("Failed to set property values: %s", err)
                self.mark_connection_error()
                return False

            if not accepted:
                _LOGGER.warning(
                    "Device rejected property setting request: %s",
                    description or "no reason given",
                )
            return accepted
