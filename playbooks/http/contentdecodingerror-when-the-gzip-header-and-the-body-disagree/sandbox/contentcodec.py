"""Decode and diagnose HTTP Content-Encoding bodies without the silent cases.

The client libraries disagree about a body that does not match its Content-Encoding header:
some raise, some return the encoded bytes untouched, and all of them return a truncated
stream as if it had finished. This module decodes each coding strictly and names what a
raw body actually is.
"""
from __future__ import annotations

import zlib

MAX_CHAIN = 5
GZIP_WBITS = 16 + 15        # 16 + zlib.MAX_WBITS: gzip header and trailer
ZLIB_WBITS = 15             # zlib.MAX_WBITS: zlib header and trailer
RAW_DEFLATE_WBITS = -15     # RFC 1951 raw deflate, no header or trailer
GZIP_MAGIC = b"\x1f\x8b"
DECODED_CODINGS = ("gzip", "x-gzip", "deflate", "identity")
NEEDS_LIBRARY = {"br": "brotli", "zstd": "zstandard"}


class ContentCodecError(Exception):
    """A body that Content-Encoding promised to encode and that could not be decoded."""

    def __init__(self, reason: str, layer: str = "", detail: str = "") -> None:
        self.reason = reason
        self.layer = layer
        self.detail = detail
        text = f"{reason}: {detail}" if detail else reason
        if layer:
            text = f"{reason} ({layer}): {detail}" if detail else f"{reason} ({layer})"
        super().__init__(text)


def parse_encoding(header: str | None) -> list[str]:
    """The content codings in a Content-Encoding header, lowercased, as sent.

    The order is the order the codings were applied (RFC 9110, section 8.4), so decoding
    walks the list from the end. An empty or missing header is an empty list.
    """
    if not header:
        return []
    return [coding for coding in (part.strip().lower() for part in header.split(",")) if coding]


def looks_like_gzip(data: bytes) -> bool:
    """True when data starts with the two gzip magic bytes."""
    return data[:2] == GZIP_MAGIC


def _gunzip(raw: bytes, layer: str) -> bytes:
    """Decode one gzip layer, every member in turn, and require the stream to end."""
    if not looks_like_gzip(raw):
        raise ContentCodecError("not_compressed", layer, "no gzip magic at the start")
    out = bytearray()
    data = raw
    while data:
        if not looks_like_gzip(data):
            raise ContentCodecError("trailing_data", layer, f"{len(data)} trailing bytes")
        obj = zlib.decompressobj(GZIP_WBITS)
        try:
            out += obj.decompress(data)
            out += obj.flush()
        except zlib.error as exc:
            detail = str(exc)
            if "incorrect header check" in detail:
                raise ContentCodecError("not_compressed", layer, detail) from exc
            if "incorrect data check" in detail:
                raise ContentCodecError("checksum_mismatch", layer, detail) from exc
            raise ContentCodecError("bad_stream", layer, detail) from exc
        if not obj.eof:
            raise ContentCodecError("truncated", layer, f"{len(raw)} bytes, no end marker")
        data = obj.unused_data
    return bytes(out)


def _inflate(raw: bytes, layer: str) -> bytes:
    """Decode one deflate layer as RFC 1950 zlib, or as raw RFC 1951 deflate."""
    errors = []
    for wbits, name in ((ZLIB_WBITS, "zlib"), (RAW_DEFLATE_WBITS, "raw")):
        obj = zlib.decompressobj(wbits)
        try:
            out = obj.decompress(raw) + obj.flush()
        except zlib.error as exc:
            errors.append(f"{name}: {exc}")
            continue
        if not obj.eof:
            raise ContentCodecError("truncated", layer, f"{name} stream, {len(raw)} bytes, no end marker")
        return out
    raise ContentCodecError("not_compressed", layer, "; ".join(errors))


def decode_body(raw: bytes, header: str | None) -> bytes:
    """Decode raw with every coding the header names, last applied first.

    An empty body comes back empty: a 204, 304 or HEAD response has no body whatever the
    header says. Any other body must decode fully; a stream that stops before its end
    marker raises ContentCodecError with reason 'truncated' instead of returning the part
    that decoded.
    """
    codings = parse_encoding(header)
    if len(codings) > MAX_CHAIN:
        raise ContentCodecError("chain_too_long", "", f"{len(codings)} codings")
    data = raw
    for layer in reversed(codings):
        if layer == "identity":
            continue
        if not data:
            return b""
        if layer in ("gzip", "x-gzip"):
            data = _gunzip(data, layer)
        elif layer == "deflate":
            data = _inflate(data, layer)
        elif layer in NEEDS_LIBRARY:
            raise ContentCodecError("missing_decoder", layer, f"needs the {NEEDS_LIBRARY[layer]} package")
        else:
            raise ContentCodecError("unknown_coding", layer, layer)
    return data


def diagnose(header: str | None, raw: bytes) -> dict:
    """Name what a body is, given the Content-Encoding header sent with it.

    Returns a dict: the codings parsed from the header, a verdict, the decoded length when
    decoding succeeded and a one-line detail. Verdicts: no_encoding, empty_with_encoding,
    ok, double_encoded, not_compressed, checksum_mismatch, bad_stream, truncated,
    trailing_data, missing_decoder, unknown_coding, chain_too_long.
    """
    codings = parse_encoding(header)
    report = {"header": header or "", "codings": codings, "raw_bytes": len(raw),
              "decoded_bytes": None, "verdict": "ok", "detail": ""}
    if not codings or codings == ["identity"]:
        report.update(verdict="no_encoding", decoded_bytes=len(raw))
        return report
    if not raw:
        report.update(verdict="empty_with_encoding", decoded_bytes=0)
        return report
    try:
        decoded = decode_body(raw, header)
    except ContentCodecError as exc:
        report.update(verdict=exc.reason, detail=exc.detail)
        return report
    report["decoded_bytes"] = len(decoded)
    if codings[-1] in ("gzip", "x-gzip") and looks_like_gzip(decoded):
        report.update(verdict="double_encoded",
                      detail="the decoded body is itself a gzip stream")
        return report
    return report


CLIENT_DECODER_ERRORS = ("ContentDecodingError", "DecodeError", "DecodingError",
                         "ClientPayloadError", "ClientResponseError")

CLIENT_MESSAGES = (
    ("incorrect header check", "not_compressed"),
    ("incorrect data check", "checksum_mismatch"),
    ("invalid stored block lengths", "bad_stream"),
    ("invalid block type", "bad_stream"),
    ("invalid distance too far back", "bad_stream"),
    ("can not decode content-encoding: brotli", "missing_decoder"),
    ("can not decode content-encoding: zstandard", "missing_decoder"),
    ("unrecognized content encoding type", "unsupported_encoding"),
    ("unrecognized or bad http content or transfer-encoding", "unsupported_encoding"),
    ("failed writing received data", "trailing_data"),
)

CAUSE_FIX = {
    "not_compressed": "The body was never encoded: check the server or proxy that set Content-Encoding.",
    "checksum_mismatch": "The stream arrived complete but corrupt: retry from a different edge or origin.",
    "bad_stream": "The bytes start like an encoded stream and are not one: check for a partial write or truncation.",
    "truncated": "The stream ended early: compare Content-Length, and check what the server returned into the body.",
    "trailing_data": "Bytes follow the stream: a proxy appended data, or the body was encoded twice.",
    "double_encoded": "One decode left another encoded layer: remove one gzip stage from the response path.",
    "missing_decoder": "The client has no decoder for this coding: install it or stop advertising it in Accept-Encoding.",
    "unsupported_encoding": "The client does not understand this coding name: fix the header or the client.",
    "unknown_coding": "The header names a coding the decoder does not know.",
    "decoder_error": "A client decoder refused the body: read its message for the zlib error.",
    "unknown": "No decoder message matched: read the bytes with diagnose().",
}


def classify(exc: BaseException | str) -> dict:
    """Map a client exception, or its text, to the cause its message names.

    The exception chain is walked, because several clients wrap the zlib error: aiohttp's
    ClientPayloadError only says "Can not decode content-encoding: gzip" while its cause
    says "incorrect header check".
    """
    names: list[str] = []
    texts: list[str] = []
    if isinstance(exc, BaseException):
        seen: set[int] = set()
        current: BaseException | None = exc
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            names.append(type(current).__name__)
            texts.append(str(current))
            current = current.__cause__ or current.__context__
    else:
        texts.append(str(exc))
    lowered = " | ".join(texts).lower()
    cause = ""
    evidence = ""
    for needle, verdict in CLIENT_MESSAGES:
        if needle in lowered:
            cause, evidence = verdict, needle
            break
    if not cause:
        if "unrecognized content encoding" in lowered:
            cause, evidence = "unsupported_encoding", "unrecognized content encoding"
        elif any(name in CLIENT_DECODER_ERRORS for name in names) or "decoding" in lowered \
                or "decode content-encoding" in lowered:
            cause, evidence = "decoder_error", names[-1] if names else "decoder message"
        else:
            cause = "unknown"
            evidence = names[0] if names else "text"
    layer = "client decoder" if cause not in ("unknown",) else "not identified"
    return {"cause": cause, "layer": layer, "evidence": evidence, "fix": CAUSE_FIX[cause],
            "names": names}
