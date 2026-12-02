# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
# SPDX-License-Identifier: Apache-2.0
#
"""Codec for the RainMaker Neo local control endpoints.

Each endpoint takes one encrypted body over the protocomm session:

- ``get_params`` and ``get_config`` answer a ``CmdGetData`` with one fragment
  of the JSON document. The client asks for offset 0, which makes the device
  build the document, then for each next offset until it holds ``TotalLen``.
- ``set_params`` takes ``{device: {param: value}}`` and answers
  ``{"status": "success"}`` or ``{"status": "fail", ...}``.

The wire contract is ``local_ctrl.proto`` of the esp_rmaker_neo component.
"""

import json
from typing import TYPE_CHECKING, NamedTuple

from .local_ctrl_codec import to_bytes
from .protocol import rmaker_local_ctrl_pb2 as pb

if TYPE_CHECKING:
    from .security.security import Security

ENDPOINT_GET_PARAMS = "get_params"
ENDPOINT_GET_CONFIG = "get_config"
ENDPOINT_SET_PARAMS = "set_params"

# RMakerLocalCtrlDataType, by the endpoint that serves it. The firmware checks
# the field against the endpoint and answers InvalidParam where they differ.
DATA_TYPE_BY_ENDPOINT = {
    ENDPOINT_GET_PARAMS: pb.TypeParams,
    ENDPOINT_GET_CONFIG: pb.TypeConfig,
}

STATUS_SUCCESS = pb.Success

SET_STATUS_KEY = "status"
SET_STATUS_SUCCESS = "success"
SET_DESCRIPTION_KEY = "description"


class DataFragment(NamedTuple):
    """One answer to a ``CmdGetData``: a slice of the document and where it sits."""

    status: int
    offset: int
    payload: bytes
    total_len: int

    @property
    def ok(self) -> bool:
        """Whether the device answered with a fragment rather than an error."""
        return self.status == STATUS_SUCCESS

    @property
    def status_name(self) -> str:
        """The status as the schema names it, for the log."""
        try:
            return pb.RMakerLocalCtrlStatus.Name(self.status)
        except ValueError:
            return str(self.status)


def get_data_request(security_ctx: "Security", endpoint: str, offset: int) -> str:
    """Create the encrypted request for the fragment at ``offset``.

    Raises:
        KeyError: ``endpoint`` is not one that serves a document.
    """
    req = pb.RMakerLocalCtrlPayload()
    req.msg = pb.TypeCmdGetData
    req.cmdGetData.DataType = DATA_TYPE_BY_ENDPOINT[endpoint]
    req.cmdGetData.Offset = offset
    return security_ctx.encrypt_data(req.SerializeToString()).decode("latin-1")


def parse_data_response(security_ctx: "Security", response: str | bytes) -> DataFragment:
    """Decrypt one answer to a ``CmdGetData``.

    Raises:
        ValueError: The answer decrypted to something that is not a
            ``RespGetData``.
        DecodeError: It did not decrypt to a message at all.
        InvalidTag: It was not encrypted under this session (sec2).
    """
    resp = pb.RMakerLocalCtrlPayload()
    resp.ParseFromString(security_ctx.decrypt_data(to_bytes(response)))
    if resp.msg != pb.TypeRespGetData or not resp.HasField("respGetData"):
        raise ValueError("answer to CmdGetData is not a RespGetData")
    data = resp.respGetData
    return DataFragment(
        status=data.Status,
        offset=data.Buf.Offset,
        payload=bytes(data.Buf.Payload),
        total_len=data.Buf.TotalLen,
    )


def set_params_request(security_ctx: "Security", params_json: str | bytes) -> str:
    """Create the encrypted ``set_params`` body from the params JSON."""
    body = params_json.encode("utf-8") if isinstance(params_json, str) else params_json
    return security_ctx.encrypt_data(body).decode("latin-1")


def parse_set_params_response(
    security_ctx: "Security", response: str | bytes
) -> tuple[bool, str | None]:
    """Decrypt the answer to a ``set_params``.

    Returns:
        Whether the device accepted the write, and what it said if it did not.

    Raises:
        ValueError: The answer decrypted to something that is not the JSON
            status object.
        InvalidTag: It was not encrypted under this session (sec2).
    """
    plain = security_ctx.decrypt_data(to_bytes(response))
    # json.JSONDecodeError and UnicodeDecodeError are both ValueError.
    result = json.loads(bytes(plain).decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("answer to set_params is not a JSON object")
    accepted = result.get(SET_STATUS_KEY) == SET_STATUS_SUCCESS
    description = result.get(SET_DESCRIPTION_KEY)
    return accepted, str(description) if description else None
