# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Test the codec for the RainMaker Neo local control endpoints.

The expected bytes are spelled out rather than built with the generated
classes, so a changed field number fails here. The request bytes are what the
reference client in esp-rainmaker-neo-firmware produces.
"""

from google.protobuf.message import DecodeError
import pytest

from custom_components.esp_weaver.iot.local_ctrl import rmaker_ctrl_codec as codec
from tests.iot.neo_fake import PlainSecurity

# RMakerLocalCtrlPayload{cmdGetData(10): CmdGetData{DataType(1)=1, Offset(2)=200}}
GET_CONFIG_AT_200 = bytes.fromhex("5205080110c801")
# TypeParams and offset 0 are both the default, so the message inside is empty.
GET_PARAMS_AT_0 = bytes.fromhex("5200")
# RMakerLocalCtrlPayload{msg(1)=TypeRespGetData, respGetData(11): RespGetData{
#   Buf(2): PayloadBuf{Offset(1)=200, Payload(2)='{"a":1}', TotalLen(3)=207}}}
FRAGMENT_AT_200 = bytes.fromhex("08015a11120f08c80112077b2261223a317d18cf01")
# RespGetData{Status(1)=Fail}, as answered to a read that did not start at 0.
FRAGMENT_FAIL = bytes.fromhex("08015a020801")


class Scrambler(PlainSecurity):
    """A session that changes every byte, to show what is and is not encrypted."""

    def encrypt_data(self, data: bytes) -> bytes:
        """Flip every bit."""
        return bytes(b ^ 0xFF for b in data)

    def decrypt_data(self, data: bytes) -> bytes:
        """Flip every bit back."""
        return bytes(b ^ 0xFF for b in data)


class TestGetDataRequest:
    """Asking for one fragment of a document."""

    def test_config_at_an_offset(self) -> None:
        """The type is the endpoint's, the offset the one asked for."""
        request = codec.get_data_request(PlainSecurity(), "get_config", 200)

        assert request.encode("latin-1") == GET_CONFIG_AT_200

    def test_params_from_the_start(self) -> None:
        """Offset 0 is what makes the device build the document."""
        request = codec.get_data_request(PlainSecurity(), "get_params", 0)

        assert request.encode("latin-1") == GET_PARAMS_AT_0

    def test_the_request_is_encrypted_under_the_session(self) -> None:
        """What goes on the wire is what the session made of the message."""
        request = codec.get_data_request(Scrambler(), "get_config", 200)

        assert request.encode("latin-1") == bytes(b ^ 0xFF for b in GET_CONFIG_AT_200)

    def test_only_the_two_documents_can_be_asked_for(self) -> None:
        """``set_params`` serves no document, and nothing else does either."""
        with pytest.raises(KeyError):
            codec.get_data_request(PlainSecurity(), "set_params", 0)


class TestParseDataResponse:
    """Reading one fragment back."""

    def test_a_fragment_says_where_it_sits(self) -> None:
        """Offset, payload and the length of the whole document."""
        fragment = codec.parse_data_response(PlainSecurity(), FRAGMENT_AT_200)

        assert fragment.ok
        assert fragment.offset == 200
        assert fragment.payload == b'{"a":1}'
        assert fragment.total_len == 207

    def test_the_answer_is_taken_as_text_or_bytes(self) -> None:
        """The transport hands back latin-1 text; either is the same answer."""
        as_text = codec.parse_data_response(
            PlainSecurity(), FRAGMENT_AT_200.decode("latin-1")
        )

        assert as_text == codec.parse_data_response(PlainSecurity(), FRAGMENT_AT_200)

    def test_the_answer_is_decrypted_under_the_session(self) -> None:
        """What comes off the wire is run through the session first."""
        wire = bytes(b ^ 0xFF for b in FRAGMENT_AT_200)

        assert codec.parse_data_response(Scrambler(), wire).payload == b'{"a":1}'

    def test_a_refusal_is_named(self) -> None:
        """The status is the firmware's word for what went wrong."""
        fragment = codec.parse_data_response(PlainSecurity(), FRAGMENT_FAIL)

        assert not fragment.ok
        assert fragment.status_name == "Fail"
        assert fragment.payload == b""

    def test_a_status_nobody_knows_is_its_number(self) -> None:
        """Firmware newer than this schema is still reported."""
        fragment = codec.DataFragment(status=9, offset=0, payload=b"", total_len=0)

        assert fragment.status_name == "9"

    def test_a_request_echoed_back_is_not_an_answer(self) -> None:
        """Only a RespGetData answers a CmdGetData."""
        with pytest.raises(ValueError, match="not a RespGetData"):
            codec.parse_data_response(PlainSecurity(), GET_CONFIG_AT_200)

    def test_what_is_not_a_message_is_refused(self) -> None:
        """A session out of step decrypts to noise."""
        with pytest.raises(DecodeError):
            codec.parse_data_response(PlainSecurity(), b"\xff\xff\xff\xff")


class TestSetParams:
    """Writing the params, which go as JSON and not as a message."""

    def test_the_body_is_the_json_as_it_is(self) -> None:
        """No envelope: the handler parses what it decrypts as JSON."""
        request = codec.set_params_request(
            PlainSecurity(), '{"Light": {"Power": true}}'
        )

        assert request.encode("latin-1") == b'{"Light": {"Power": true}}'

    def test_text_outside_ascii_goes_as_utf8(self) -> None:
        """A name in another script reaches the device as the JSON spelled it."""
        request = codec.set_params_request(PlainSecurity(), '{"灯": {"Name": "客厅"}}')

        assert request.encode("latin-1") == '{"灯": {"Name": "客厅"}}'.encode()

    def test_bytes_are_sent_unchanged(self) -> None:
        """A body already encoded is not encoded again."""
        request = codec.set_params_request(Scrambler(), b"{}")

        assert request.encode("latin-1") == bytes(b ^ 0xFF for b in b"{}")

    def test_success_is_an_accepted_write(self) -> None:
        """The one answer that means the device applied it."""
        accepted, description = codec.parse_set_params_response(
            PlainSecurity(), b'{"status":"success"}'
        )

        assert accepted
        assert description is None

    def test_a_failure_says_why(self) -> None:
        """The reason is the device's, to go in the log."""
        accepted, description = codec.parse_set_params_response(
            PlainSecurity(),
            '{"status":"fail","description":"failed to set params"}',
        )

        assert not accepted
        assert description == "failed to set params"

    @pytest.mark.parametrize("answer", [b"", b"not json", b"[1]", b"\xff\xfe"])
    def test_what_is_not_the_status_object_is_refused(self, answer: bytes) -> None:
        """An empty or garbled answer is a broken session, not a refused write."""
        with pytest.raises(ValueError):
            codec.parse_set_params_response(PlainSecurity(), answer)
