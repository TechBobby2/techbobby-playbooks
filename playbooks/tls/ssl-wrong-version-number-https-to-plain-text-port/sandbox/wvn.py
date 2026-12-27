#!/usr/bin/env python3
"""wvn.py - name the first record behind ssl.SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number.

Standard library only: a five-byte TLS record header reader, a reason-to-gate table, and one
explain() that turns an ssl.SSLError (or any BaseException) plus the first bytes the peer sent
into the gate and the next change. WRONG_VERSION_NUMBER is chosen in OpenSSL before any
handshake message is parsed: the record version in bytes one and two is not 0x03xx and the
five bytes do not start with an HTTP method. After the first record a later record whose
version disagrees is rejected the same way with alert 70 on the wire, but CPython then raises
'[SSL] record layer failure' with no reason (the last of two OpenSSL queue entries), which
gets its own gate. from_text() and reason_of() also read a curl or openssl error line that
carries error:0A00010B (SSL_R_WRONG_VERSION_NUMBER) or the words 'wrong version number'.
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import sys

CONTENT_TYPES = {
    20: "change_cipher_spec",
    21: "alert",
    22: "handshake",
    23: "application_data",
}

RECORD_VERSIONS = {
    0x0300: "SSL 3.0",
    0x0301: "TLS 1.0",
    0x0302: "TLS 1.1",
    0x0303: "TLS 1.2",
    0x0304: "TLS 1.3",
}

HTTP_PREFIXES = ("GET ", "POST ", "HEAD ", "PATCH", "OPTIO", "DELET", "TRACE", "PUT ")
PROXY_PREFIX = "CONNE"

GATES = {
    "plain-text-port": (
        "the first five bytes do not carry a 0x03 record version: the port is not a TLS "
        "listener. Point the TLS client at the TLS port (443 or 8443), and use the client "
        "of the protocol this port actually speaks"),
    "http-request": (
        "the five bytes start with an HTTP method: the peer is an HTTPS listener that received "
        "a plaintext request. Send an HTTPS request to this port, or an HTTP one to the plain "
        "port"),
    "https-proxy-request": (
        "CONNECT arrived at the TLS port: it is an HTTP proxy tunnel request. Send it to the "
        "proxy port, not the TLS port"),
    "unexpected-eof": (
        "the peer closed before sending a ServerHello (fewer than five bytes arrived): wrong "
        "port, idle timeout, or a plain service that closes on binary input. Compare the "
        "port's protocol with openssl s_client"),
    "handshake-timeout": (
        "no ServerHello arrived within the socket timeout: the peer accepted TCP and stayed "
        "silent. Check whether the port speaks TLS at all before raising the timeout"),
    "alert-protocol-version": (
        "the peer sent a protocol_version alert: client and server share no TLS version. "
        "Align minimum_version/maximum_version with the server's ssl_protocols"),
    "alert-handshake-failure": (
        "the peer sent a handshake_failure alert: no shared cipher suite, or a client "
        "certificate the server requires"),
    "unexpected-message": (
        "the record header is valid TLS framing (version major 3) but the message inside is "
        "not a ServerHello: the port is TLS-framed but not what the client expects, for "
        "example the client's own ClientHello echoed back"),
    "record-layer-failure": (
        "the record layer failed after the first record, and CPython reports the last OpenSSL "
        "queue entry ('[SSL] record layer failure') with no reason. Read the queue with "
        "openssl s_client or ERR_print_errors: after a 0x03xx first header a later record "
        "with a different version puts WRONG_VERSION_NUMBER at tlsany_meth.c:81 first on "
        "the queue and alert 70 (protocol_version) on the wire"),
    "other": "not one of the WRONG_VERSION_NUMBER family",
}

SAMPLES = (
    "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)",
    "[SSL: HTTP_REQUEST] http request (_ssl.c:1011)",
    "[SSL: HTTPS_PROXY_REQUEST] https proxy request (_ssl.c:1011)",
    "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1011)",
)

SSL_TEXT = re.compile(r"\[SSL: ([A-Z0-9_]+)\] (.*?) \(_ssl\.c:(\d+)\)")
LIB_TEXT = re.compile(r"\[SSL\] (.+?) \(_ssl\.c:(\d+)\)")
CURL_TEXT = re.compile(r"error:([0-9A-Fa-f]{8}):")
CURL_WRONG_VERSION = "0A00010B"
CURL_LINE = re.compile(r"curl: \(\d+\)|error:[0-9A-Fa-f]{8}|SSL routines|SSL_connect|"
                       r"tls_validate_record_header")
HEX_CLEAN = re.compile(r"[\s:,-]+")


def _curl_code(text: str) -> str | None:
    """The OpenSSL error code when a curl or openssl line means WRONG_VERSION_NUMBER:
    error:0A00010B (library 10 SSL, reason 0x10B = 267), or the words 'wrong version number'
    on a line that names curl, an OpenSSL error line or s_client. None otherwise."""
    curl = CURL_TEXT.search(text)
    if curl and curl.group(1).upper() == CURL_WRONG_VERSION:
        return CURL_WRONG_VERSION
    if "wrong version number" in text.lower() and CURL_LINE.search(text):
        return curl.group(1).upper() if curl else CURL_WRONG_VERSION
    return None


def from_text(text: str) -> ssl.SSLError:
    """Rebuild the ssl.SSLError a log line describes: '[SSL: REASON] text (_ssl.c:NNNN)' or
    '[SSL] text (_ssl.c:NNNN)' (no reason named, as CPython raises for a record layer failure).
    A log line that prefixes the exception, 'ssl.SSLError: [SSL: ...] ...', is accepted too, and
    so is a curl or openssl error line carrying error:0A00010B or 'wrong version number'; the
    code it carried is kept in .openssl_code."""
    stripped = text.strip()
    match = SSL_TEXT.search(stripped)
    if match:
        exc = ssl.SSLError(1, match.group(0))
        exc.reason = match.group(1)
        exc.library = "SSL"
        exc.code_line = int(match.group(3))
        return exc
    library_only = LIB_TEXT.search(stripped)
    if library_only:
        exc = ssl.SSLError(1, library_only.group(0))
        exc.reason = None
        exc.library = "SSL"
        exc.code_line = int(library_only.group(2))
        return exc
    code = _curl_code(stripped)
    if code:
        exc = ssl.SSLError(1, stripped)       # str(exc) is the line itself
        exc.errno = None                      # a curl line carries no Python errno
        exc.reason = "WRONG_VERSION_NUMBER"
        exc.library = "SSL"
        exc.code_line = None
        exc.openssl_code = code
        return exc
    raise ValueError(f"not an [SSL: REASON] message: {text!r}")


def reason_of(exc: BaseException) -> str | None:
    """The reason mnemonic: exc.reason when present, otherwise parsed from the message."""
    reason = getattr(exc, "reason", None)
    if isinstance(reason, str) and reason:
        return reason
    message = str(exc).strip()
    match = SSL_TEXT.search(message)
    if match:
        return match.group(1)
    library_only = LIB_TEXT.search(message)
    if library_only and library_only.group(1) == "record layer failure":
        return "RECORD_LAYER_FAILURE"
    if _curl_code(message):
        return "WRONG_VERSION_NUMBER"
    if type(exc).__name__.endswith("TimeoutError") or "timed out" in message:
        return "HANDSHAKE_TIMEOUT"
    return None


def record_header(data: bytes) -> dict:
    """Read the five-byte TLS record header: one type byte, two version bytes, two length bytes."""
    if len(data) < 5:
        return {"enough": False, "bytes": len(data)}
    version = (data[1] << 8) | data[2]
    return {
        "enough": True,
        "type_byte": data[0],
        "type": CONTENT_TYPES.get(data[0], f"unknown({data[0]})"),
        "version": f"0x{version:04x}",
        "version_major": data[1],
        "version_name": RECORD_VERSIONS.get(version, "unknown"),
        "length": (data[3] << 8) | data[4],
    }


def parse_hex(text: str) -> bytes:
    """'48 54 54 50 2f', '48:54:54:50:2f' or '485454502f' -> bytes."""
    cleaned = HEX_CLEAN.sub("", text.strip())
    return bytes.fromhex(cleaned)


def gate(exc: BaseException, first_bytes: bytes | None = None) -> str:
    """The gate label for a failed handshake; first_bytes can only refine a valid framing.

    Any BaseException is accepted and none is swallowed: asyncio.CancelledError and
    KeyboardInterrupt have no reason and land on 'other', so a caller that catches
    BaseException can re-raise them before calling explain().
    """
    reason = reason_of(exc)
    if reason == "WRONG_VERSION_NUMBER":
        if first_bytes is not None:
            header = record_header(first_bytes)
            if header["enough"] and header["version_major"] == 3:
                return "unexpected-message"
        return "plain-text-port"
    if reason == "HTTP_REQUEST":
        return "http-request"
    if reason == "HTTPS_PROXY_REQUEST":
        return "https-proxy-request"
    if reason in ("UNEXPECTED_EOF_WHILE_READING", "SSLEOFError"):
        return "unexpected-eof"
    if reason == "HANDSHAKE_TIMEOUT":
        return "handshake-timeout"
    if reason in ("TLSV1_ALERT_PROTOCOL_VERSION", "UNSUPPORTED_PROTOCOL",
                  "TLSV1_ALERT_INAPPROPRIATE_FALLBACK"):
        return "alert-protocol-version"
    if reason in ("SSLV3_ALERT_HANDSHAKE_FAILURE", "TLSV1_ALERT_HANDSHAKE_FAILURE",
                  "SSLV3_ALERT_NO_SHARED_CIPHER", "SSLV3_ALERT_NO_CIPHER"):
        return "alert-handshake-failure"
    if reason == "UNEXPECTED_MESSAGE":
        return "unexpected-message"
    if reason == "RECORD_LAYER_FAILURE":
        return "record-layer-failure"
    return "other"


def explain(exc: BaseException, first_bytes: bytes | None = None) -> dict:
    """The reason, the gate that most likely answered, the first-record header and the action.

    Accepts any BaseException and never raises for it. With first_bytes the five-byte header is
    parsed and reported; a WRONG_VERSION_NUMBER whose header version major is 3 is reported as
    unexpected-message instead of plain-text-port, and the action says the header is valid TLS
    framing. When the first bytes start with HTTP/ the action says the peer answered with HTTP
    and points at http://; any other non-TLS bytes (an SSH banner, a binary greeting) keep the
    port's own protocol in view: use that service's client and check the port number, not
    http://. '[SSL] record layer failure' (reason None) is its own gate; with a valid 0x03xx
    first header the action names the queue: WRONG_VERSION_NUMBER (0A00010B) first, record
    layer failure (0A000139) last, alert 70 sent.
    """
    reason = reason_of(exc)
    kind = gate(exc, first_bytes)
    code = getattr(exc, "errno", None)
    record = {
        "class": type(exc).__name__,
        "library": getattr(exc, "library", None) if isinstance(getattr(exc, "library", None),
                                                               str) else None,
        "errno": code if isinstance(code, int) else None,
        "reason": reason or type(exc).__name__,
        "message": " ".join(str(exc).split()),
        "gate": kind,
        "action": GATES[kind],
    }
    if first_bytes is not None:
        header = record_header(first_bytes)
        record["header"] = header
        record["first_bytes"] = first_bytes[:5].decode("latin-1")
        if kind == "plain-text-port" and header["enough"]:
            if first_bytes[:5].startswith((b"HTTP/", b"HTTP ")):
                record["action"] = ("the peer answered with HTTP: the port speaks plain HTTP. "
                                    "Use http:// for this port, or the TLS port for https://")
            else:
                record["action"] = (
                    "the port answered with bytes that are not HTTP and not a 0x03 TLS record "
                    "(a protocol banner such as SSH, or binary): check that the port number "
                    "is the service you meant and use that service's own client; send "
                    "https:// to the TLS port")
        if reason == "WRONG_VERSION_NUMBER" and header["enough"] and header["version_major"] == 3:
            record["action"] = (f"the first record header is valid TLS framing "
                                f"({header['version']}): the version mismatch came later, so "
                                "align minimum_version/maximum_version with ssl_protocols")
        if kind == "unexpected-message" and header["enough"] and header["type"] == "handshake":
            record["action"] += f"; header {header['version']} {header['type']}"
        if (kind == "record-layer-failure" and header["enough"]
                and header["version_major"] == 3):
            record["action"] = (f"the first record header is valid TLS framing "
                                f"({header['version']}): a later record failed at "
                                "tlsany_meth.c:81; the queue holds WRONG_VERSION_NUMBER "
                                "(0A00010B) then record layer failure (0A000139), and the "
                                "peer was sent alert 70")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Name the gate behind ssl.SSLError: WRONG_VERSION_NUMBER.")
    parser.add_argument("--text", help="a '[SSL: REASON] message (_ssl.c:NNNN)' line, an "
                                       "'[SSL] text (_ssl.c:NNNN)' line, or a timeout message")
    parser.add_argument("--hex", dest="hex_bytes",
                        help="the first bytes the peer sent, hex: '48 54 54 50 2f'")
    parser.add_argument("--json", action="store_true", help="print one JSON dictionary")
    args = parser.parse_args(argv)
    if args.text:
        try:
            exc = from_text(args.text)
        except ValueError:
            if "timed out" in args.text:
                exc = TimeoutError(args.text)
            else:
                raise
        first = parse_hex(args.hex_bytes) if args.hex_bytes else None
        record = explain(exc, first)
        if args.json:
            print(json.dumps(record, ensure_ascii=False, sort_keys=True))
        else:
            print(f"{record['reason']}: gate {record['gate']} - {record['action']}")
        return 0
    for sample in SAMPLES:
        record = explain(from_text(sample))
        print(f"{record['reason']}: gate {record['gate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
