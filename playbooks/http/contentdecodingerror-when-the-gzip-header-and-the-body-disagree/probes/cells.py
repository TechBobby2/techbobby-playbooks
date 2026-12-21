"""The response cells this article measures: one raw HTTP response per cell.

Every cell names the status line, the Content-Encoding header value and the exact body
bytes a server sends. The bodies are built once from one JSON payload so every client
in the matrix sees the same bytes.

Fields:
    name       cell id used in results/02_cells.json
    group      control | declared | truncated | chain | names
    status     HTTP status code
    header     Content-Encoding value, or None for a response without the header
    body       how build() makes the body bytes (see BODY_BUILDERS)
    label      the one-line description the article's tables print
"""
from __future__ import annotations

import hashlib
import json
import zlib

PAYLOAD = json.dumps({
    "service": "checkout",
    "event": "payment_authorized",
    "order": 84721,
    "currency": "USD",
    "amount": 129.00,
    "region": "eu-west-1",
    "trace": "a3f1c2d4e5b60718",
}, separators=(",", ":")).encode()
ERROR_PAGE = b"<h1>Not Found</h1>"
GARBAGE = b"garbage!"


def gzip_bytes(data: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return compressor.compress(data) + compressor.flush()


def raw_deflate_bytes(data: bytes) -> bytes:
    compressor = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    return compressor.compress(data) + compressor.flush()


GZ = gzip_bytes(PAYLOAD)
GZ_TWICE = gzip_bytes(GZ)
ZLIB = zlib.compress(PAYLOAD)
RAW_DEFLATE = raw_deflate_bytes(PAYLOAD)


def _flip_crc(stream: bytes) -> bytes:
    """A complete gzip stream whose stored CRC32 has its high bits flipped."""
    changed = bytearray(stream)
    changed[-8] ^= 0xFF
    return bytes(changed)


BODY_BUILDERS = {
    "payload": lambda: PAYLOAD,
    "error_page": lambda: ERROR_PAGE,
    "gzip": lambda: GZ,
    "gzip_twice": lambda: GZ_TWICE,
    "gzip_magic_only": lambda: b"\x1f\x8b\x08\x00" + b"\x00" * 20,
    "gzip_bad_crc": lambda: _flip_crc(GZ),
    "gzip_half": lambda: GZ[: len(GZ) // 2],
    "gzip_header_only": lambda: GZ[:10],
    "gzip_no_trailer4": lambda: GZ[:-4],
    "gzip_no_trailer8": lambda: GZ[:-8],
    "gzip_two_members": lambda: gzip_bytes(PAYLOAD[:20]) + gzip_bytes(PAYLOAD[20:]),
    "gzip_trailing": lambda: GZ + GARBAGE,
    "zlib": lambda: ZLIB,
    "raw_deflate": lambda: RAW_DEFLATE,
    "zlib_half": lambda: ZLIB[: len(ZLIB) // 2],
    "empty": lambda: b"",
}

CELLS = [
    # ---------------------------------------------------------------- controls
    {"name": "no_ce", "group": "control", "status": 200, "header": None,
     "body": "payload", "label": "no Content-Encoding, plain JSON"},
    {"name": "identity", "group": "control", "status": 200, "header": "identity",
     "body": "payload", "label": "Content-Encoding: identity, plain JSON"},
    {"name": "gzip_ok", "group": "control", "status": 200, "header": "gzip",
     "body": "gzip", "label": "gzip header over a valid gzip stream"},
    {"name": "deflate_zlib_ok", "group": "control", "status": 200, "header": "deflate",
     "body": "zlib", "label": "deflate header over an RFC 1950 zlib stream"},
    {"name": "deflate_raw_ok", "group": "control", "status": 200, "header": "deflate",
     "body": "raw_deflate", "label": "deflate header over a raw RFC 1951 stream"},
    {"name": "gzip_empty", "group": "control", "status": 200, "header": "gzip",
     "body": "empty", "label": "gzip header, 200, Content-Length: 0"},
    {"name": "gzip_204", "group": "control", "status": 204, "header": "gzip",
     "body": "empty", "label": "gzip header on a 204 with no body"},

    # ---------------------------------------------------------------- declared, not applied
    {"name": "gzip_plain", "group": "declared", "status": 200, "header": "gzip",
     "body": "payload", "label": "gzip header, plain JSON body"},
    {"name": "gzip_404_plain", "group": "declared", "status": 404, "header": "gzip",
     "body": "error_page", "label": "gzip header on a 404 HTML error page"},
    {"name": "gzip_magic_only", "group": "declared", "status": 200, "header": "gzip",
     "body": "gzip_magic_only", "label": "gzip header, gzip magic then zeros"},
    {"name": "gzip_crc", "group": "declared", "status": 200, "header": "gzip",
     "body": "gzip_bad_crc", "label": "valid gzip stream, one CRC byte flipped"},
    {"name": "deflate_plain", "group": "declared", "status": 200, "header": "deflate",
     "body": "payload", "label": "deflate header, plain JSON body"},

    # ---------------------------------------------------------------- truncated
    {"name": "gzip_trunc_half", "group": "truncated", "status": 200, "header": "gzip",
     "body": "gzip_half", "label": "gzip stream cut at half its length"},
    {"name": "gzip_trunc_header", "group": "truncated", "status": 200, "header": "gzip",
     "body": "gzip_header_only", "label": "gzip stream cut to its 10-byte header"},
    {"name": "gzip_trunc_trailer", "group": "truncated", "status": 200, "header": "gzip",
     "body": "gzip_no_trailer4", "label": "gzip stream missing the last 4 trailer bytes"},
    {"name": "gzip_trunc_trailer8", "group": "truncated", "status": 200, "header": "gzip",
     "body": "gzip_no_trailer8", "label": "gzip stream missing the 8-byte trailer"},
    {"name": "deflate_trunc_half", "group": "truncated", "status": 200, "header": "deflate",
     "body": "zlib_half", "label": "zlib stream cut at half its length"},

    # ---------------------------------------------------------------- chains
    {"name": "gzip_double_once", "group": "chain", "status": 200, "header": "gzip",
     "body": "gzip_twice", "label": "gzip header, body gzipped twice"},
    {"name": "gzip_double_list", "group": "chain", "status": 200, "header": "gzip, gzip",
     "body": "gzip_twice", "label": "Content-Encoding: gzip, gzip over a body gzipped twice"},
    {"name": "gzip_multi_member", "group": "chain", "status": 200, "header": "gzip",
     "body": "gzip_two_members", "label": "gzip header, two gzip members in a row"},
    {"name": "gzip_trailing", "group": "chain", "status": 200, "header": "gzip",
     "body": "gzip_trailing", "label": "valid gzip stream followed by 8 trailing bytes"},

    # ---------------------------------------------------------------- names
    {"name": "xgzip", "group": "names", "status": 200, "header": "x-gzip",
     "body": "gzip", "label": "Content-Encoding: x-gzip over a gzip stream"},
    {"name": "gzip_upper", "group": "names", "status": 200, "header": "GZIP",
     "body": "gzip", "label": "Content-Encoding: GZIP in capitals"},
    {"name": "gzip_identity_list", "group": "names", "status": 200, "header": "gzip, identity",
     "body": "gzip", "label": "Content-Encoding: gzip, identity over a gzip stream"},
    {"name": "br_plain", "group": "names", "status": 200, "header": "br",
     "body": "payload", "label": "Content-Encoding: br, plain JSON body"},
    {"name": "zstd_plain", "group": "names", "status": 200, "header": "zstd",
     "body": "payload", "label": "Content-Encoding: zstd, plain JSON body"},
    {"name": "unknown_encoding", "group": "names", "status": 200, "header": "x-custom",
     "body": "payload", "label": "Content-Encoding: x-custom, plain JSON body"},

    # ---------------------------------------------------------------- framing
    {"name": "chunked_gzip_ok", "group": "framing", "status": 200, "header": "gzip",
     "body": "gzip", "framing": "chunked", "label": "chunked framing, gzip header over a valid gzip stream"},
    {"name": "chunked_gzip_plain", "group": "framing", "status": 200, "header": "gzip",
     "body": "payload", "framing": "chunked", "label": "chunked framing, gzip header over a plain JSON body"},
    {"name": "chunked_gzip_trunc_half", "group": "framing", "status": 200, "header": "gzip",
     "body": "gzip_half", "framing": "chunked", "label": "chunked framing, gzip stream cut at half its length"},
    {"name": "gzip_close_delimited", "group": "framing", "status": 200, "header": "gzip",
     "body": "gzip", "framing": "close", "label": "gzip header, valid gzip stream, close-delimited (no Content-Length)"},
    {"name": "keepalive_gzip_trunc_half", "group": "framing", "status": 200, "header": "gzip",
     "body": "gzip_half", "framing": "keepalive", "label": "keep-alive response, gzip stream cut at half its length"},

    # ---------------------------------------------------------------- status
    {"name": "head_gzip_ok", "group": "status", "status": 200, "header": "gzip",
     "body": "gzip", "method": "HEAD", "label": "HEAD, gzip header for a valid gzip stream, no body"},
    {"name": "head_gzip_plain", "group": "status", "status": 200, "header": "gzip",
     "body": "payload", "method": "HEAD", "label": "HEAD, gzip header for a plain JSON body, no body"},
    {"name": "not_modified_gzip", "group": "status", "status": 304, "header": "gzip",
     "body": "empty", "label": "304, gzip header and no body"},
    {"name": "not_modified_plain", "group": "status", "status": 304, "header": None,
     "body": "empty", "label": "304, no Content-Encoding, no body"},
]

GROUPS = ("control", "declared", "truncated", "chain", "names", "framing", "status")

# Cells whose response carries a body: HEAD advertises the GET length and sends none, and a
# 304 sends none at all.
NO_WIRE_BODY = {"HEAD"}


def build() -> dict[str, dict]:
    """Every cell with the exact response the server sends."""
    out: dict[str, dict] = {}
    for spec in CELLS:
        body = BODY_BUILDERS[spec["body"]]()
        method = spec.get("method", "GET")
        bodyless = method in NO_WIRE_BODY or spec["status"] in (204, 304)
        wire_body = b"" if bodyless else body
        out[spec["name"]] = {
            "name": spec["name"],
            "group": spec["group"],
            "label": spec["label"],
            "status": spec["status"],
            "header": spec["header"],
            "framing": spec.get("framing", "length"),
            "method": method,
            "chunk": spec.get("chunk", 17),
            "body_len": len(body),
            "body_sha256": hashlib.sha256(body).hexdigest(),
            "wire_len": len(wire_body),
            "wire_sha256": hashlib.sha256(wire_body).hexdigest(),
            "body": body,
            "wire_body": wire_body,
        }
    return out


def payload_sha256() -> str:
    return hashlib.sha256(PAYLOAD).hexdigest()


def grouping() -> dict[str, int]:
    counts = {group: 0 for group in GROUPS}
    for spec in CELLS:
        counts[spec["group"]] += 1
    return counts
