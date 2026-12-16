"""The words quoted in the article, each with the line it came from.

RFC 6455 is quoted from the text file beside this record, library lines from the installed
packages, so a quotation that drifts from its source fails the build instead of the reader.
An RFC quotation also has to sit inside the section the record names for it: a quotation that
exists in the document but in the wrong place is the easiest way to cite a rule that is not
there.
"""
from __future__ import annotations

import json
import pathlib
import re

import aiohttp

HERE = pathlib.Path(__file__).resolve().parent.parent
RFC = HERE / "sources" / "rfc6455.txt"
SITE = pathlib.Path(aiohttp.__file__).resolve().parent.parent
OUT = HERE / "results" / "06_sources.json"

RFC_QUOTES = {
    "close_code_1006": ("7.1.5", "If _The WebSocket Connection is Closed_ and no Close control "
                                 "frame was received by the endpoint (such as could occur if the "
                                 "underlying transport connection is lost), _The WebSocket "
                                 "Connection Close Code_ is considered to be 1006."),
    "codes_disagree": ("7.1.5", "NOTE: Two endpoints may not agree on the value of _The WebSocket "
                                "Connection Close Code_."),
    "reserved_1006": ("7.4.1", "1006 is a reserved value and MUST NOT be set as a status code in "
                               "a Close control frame by an endpoint."),
    "reserved_1005": ("7.4.1", "1005 is a reserved value and MUST NOT be set as a status code in "
                               "a Close control frame by an endpoint."),
    "code_1007": ("7.4.1", "1007 indicates that an endpoint is terminating the connection because "
                           "it has received data within a message that was not consistent with "
                           "the type of the message (e.g., non-UTF-8 [RFC3629] data within a "
                           "text message)."),
    "code_1009": ("7.4.1", "1009 indicates that an endpoint is terminating the connection because "
                           "it has received a message that is too big for it to process."),
    "code_1011": ("7.4.1", "1011 indicates that a server is terminating the connection because it "
                           "encountered an unexpected condition that prevented it from fulfilling "
                           "the request."),
    "utf8_fail": ("8.1", "When an endpoint is to interpret a byte stream as UTF-8 but finds that "
                         "the byte stream is not, in fact, a valid UTF-8 stream, that endpoint "
                         "MUST _Fail the WebSocket Connection_."),
    "server_no_mask": ("5.1", "A server MUST NOT mask any frames that it sends to the client."),
    "client_masked_must": ("5.1", "A client MUST close a connection if it detects a masked frame. "
                                  "In this case, it MAY use the status code 1002 (protocol error) "
                                  "as defined in Section 7.4.1."),
    "transport_lost": ("7.2.1", "If at any point the underlying transport layer connection is "
                                "unexpectedly lost, the client MUST _Fail the WebSocket "
                                "Connection_."),
    "backoff": ("7.2.3", "The first reconnect attempt SHOULD be delayed by a random amount of "
                         "time."),
    "dos": ("7.2.3", "the server may experience what amounts to a denial-of-service attack by a "
                     "large number of clients trying to reconnect"),
}

LIB_QUOTES = {
    "ws_enum": ("websockets/frames.py", "    NORMAL_CLOSURE = 1000\n    GOING_AWAY = 1001\n"
                                        "    PROTOCOL_ERROR = 1002\n    UNSUPPORTED_DATA = 1003\n"
                                        "    # 1004 is reserved\n    NO_STATUS_RCVD = 1005\n"
                                        "    ABNORMAL_CLOSURE = 1006\n"
                                        "    INVALID_DATA = 1007\n"
                                        "    POLICY_VIOLATION = 1008\n"
                                        "    MESSAGE_TOO_BIG = 1009\n"
                                        "    MANDATORY_EXTENSION = 1010\n"
                                        "    INTERNAL_ERROR = 1011\n"
                                        "    SERVICE_RESTART = 1012"),
    "ws_str": ("websockets/exceptions.py", "            if self.sent is None:\n"
                                           "                return \"no close frame received or sent\"\n"
                                           "            else:\n"
                                           "                return f\"sent {self.sent}; no close "
                                           "frame received\""),
    "ws_side_mask": ("websockets/protocol.py", "                frame = yield from Frame.parse(\n"
                                               "                    self.reader.read_exact,\n"
                                               "                    mask=self.side is SERVER,\n"
                                               "                    max_size=max_size,"),
    "ws_mask_check": ("websockets/frames.py", "        if (True if head2 & 0b10000000 else False) "
                                              "!= mask:\n"
                                              "            raise ProtocolError(\"incorrect "
                                              "masking\")"),
    "aiohttp_code": ("aiohttp/client_ws.py", "    def _handle_ping_pong_exception(self, exc: "
                                             "BaseException) -> None:\n"
                                             "        \"\"\"Handle exceptions raised during "
                                             "ping/pong processing.\"\"\"\n"
                                             "        if self._closed:\n"
                                             "            return\n"
                                             "        self._set_closed()\n"
                                             "        # close() is never reached after this; "
                                             "release the parser here.\n"
                                             "        self._parser = None\n"
                                             "        self._close_code = "
                                             "WSCloseCode.ABNORMAL_CLOSURE\n"
                                             "        self._exception = exc\n"
                                             "        self._response.close()"),
    "aiohttp_mask_read": ("aiohttp/_websocket/reader_py.py",
                          "                self._state = READ_PAYLOAD_MASK if self._has_mask else "
                          "READ_PAYLOAD\n"
                          "\n"
                          "            # read payload mask\n"
                          "            if self._state == READ_PAYLOAD_MASK:\n"
                          "                if data_len - start_pos < 4:\n"
                          "                    break\n"
                          "                self._frame_mask = data_cstr[start_pos : start_pos + "
                          "4]\n"
                          "                start_pos += 4\n"
                          "                self._state = READ_PAYLOAD"),
    # The three lines that decide what each library does with the one code a peer may not send.
    "aiohttp_close_allow": ("aiohttp/_websocket/reader_py.py",
                            "ALLOWED_CLOSE_CODES: set[int] = {int(i) for i in WSCloseCode}"),
    "aiohttp_close_check": ("aiohttp/_websocket/reader_py.py",
                            "        elif opcode == OP_CODE_CLOSE:\n"
                            "            if len(payload) >= 2:\n"
                            "                close_code = UNPACK_CLOSE_CODE(payload[:2])[0]\n"
                            "                if close_code < 3000 and close_code not in "
                            "ALLOWED_CLOSE_CODES:\n"
                            "                    raise WebSocketError(\n"
                            "                        WSCloseCode.PROTOCOL_ERROR,\n"
                            "                        f\"Invalid close code: {close_code}\",\n"
                            "                    )"),
    "ws_close_check": ("websockets/frames.py",
                       "        if not (self.code in EXTERNAL_CLOSE_CODES or 3000 <= self.code < "
                       "5000):\n"
                       "            raise ProtocolError(\"invalid status code\")"),
    "aiohttp_unmask": ("aiohttp/_websocket/reader_py.py",
                       "                elif self._has_mask:\n"
                       "                    assert self._frame_mask is not None\n"
                       "                    payload_bytearray = data_cstr[f_start_pos:f_end_pos]  "
                       "# type: ignore[assignment]\n"
                       "                    if type(payload_bytearray) is not bytearray:\n"
                       "                        # Cython will do the conversion for us\n"
                       "                        # but we need to do it for Python and we\n"
                       "                        # will always get here in Python\n"
                       "                        payload_bytearray = bytearray(payload_bytearray)\n"
                       "                    websocket_mask(self._frame_mask, payload_bytearray)\n"
                       "                    payload = payload_bytearray"),
}

#: A section header in the plain text of the RFC: the number, two or more spaces, the title.
HEADER = re.compile(r"^(\d+(?:\.\d+)*)\.\s{2,}(\S.*)$")


def physical_lines(text: str) -> list[str]:
    """Lines as an editor counts them: form feeds and page breaks stay inside their line."""
    return text.split("\n")


def line_of(path: pathlib.Path, text: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    wanted = text.splitlines()
    for start in range(len(lines) - len(wanted) + 1):
        if lines[start:start + len(wanted)] == wanted:
            return start + 1
    raise SystemExit(f"not found in {path.name}: {wanted[0]!r}")


def sections(lines: list[str]) -> dict[str, tuple[int, int]]:
    """Every section of the RFC as a line range, from its own header to the next header."""
    starts = []
    for number, text in enumerate(lines, start=1):
        match = HEADER.match(text)
        if match and " . . ." not in text:
            starts.append((match.group(1), number))
    bounds = {}
    for index, (name, start) in enumerate(starts):
        end = starts[index + 1][1] - 1 if index + 1 < len(starts) else len(lines)
        bounds[name] = (start, end)
    return bounds


def norm(text: str) -> str:
    return " ".join(text.split())


def flattened(lines: list[str]) -> tuple[str, list[tuple[int, int]]]:
    """The document with whitespace collapsed, plus where each word starts (offset, line)."""
    parts: list[str] = []
    starts: list[tuple[int, int]] = []
    position = 0
    for number, text in enumerate(lines, start=1):
        for word in text.split():
            if parts:
                position += 1
            starts.append((position, number))
            parts.append(word)
            position += len(word)
    return " ".join(parts), starts


def line_span(quote: str, flat: str, starts: list[tuple[int, int]]) -> tuple[int, int]:
    """The first and last physical line a quotation occupies, matching across line breaks."""
    wanted = norm(quote)
    at = flat.find(wanted)
    if at < 0:
        return 0, 0
    first = last = 0
    for offset, line in starts:
        if offset <= at:
            first = last = line
        elif offset < at + len(wanted):
            last = line
        else:
            break
    return first, last


def main() -> None:
    rfc_text = RFC.read_text(encoding="utf-8")
    lines = physical_lines(rfc_text)
    flat, starts = flattened(lines)
    bounds = sections(lines)
    quotes = {}
    for key, (section, quote) in RFC_QUOTES.items():
        if norm(quote) not in flat:
            raise SystemExit(f"{key}: quotation is not in the RFC text")
        if section not in bounds:
            raise SystemExit(f"{key}: the RFC has no section {section}")
        line, line_end = line_span(quote, flat, starts)
        start, end = bounds[section]
        if not start <= line <= end:
            raise SystemExit(f"{key}: the quotation starts at line {line}, outside section "
                             f"{section} (lines {start}-{end})")
        quotes[key] = {"file": "rfc6455.txt", "section": section, "quote": norm(quote),
                       "line": line, "line_end": line_end,
                       "section_lines": f"{start}-{end}"}
    for key, (name, quote) in LIB_QUOTES.items():
        path = SITE / name
        line = line_of(path, quote)
        quotes[key] = {"file": name, "line": line, "quote": quote, "section": ""}
    record = {"quotes": quotes, "rfc_lines": len(lines),
              "rfc_sections": len(bounds),
              "quote_count": len(quotes),
              "section_check": {key: True for key in RFC_QUOTES}}
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    for key, item in sorted(quotes.items()):
        span = item.get("section_lines", "")
        print(f"{key:20} {item['file']}:{item['line']:<5} {item['section']:7} {span}")


if __name__ == "__main__":
    main()
