"""Read a UnicodeDecodeError for what it says: which byte, why, and what to do next.

The exception already carries four facts - the codec, the offset, the byte after it, and a
reason - and the reason decides the repair. This module turns those facts into a finding, finds
the line in the original bytes, and decodes a stream without ever letting a chunk boundary
invent a failure.
"""
from __future__ import annotations

import codecs
from typing import Iterable, Iterator, NamedTuple

__all__ = [
    "REASONS", "KINDS", "Finding", "describe", "line_of", "byte_probe", "try_codecs",
    "choose", "decode_stream", "preserving", "analyze", "CANDIDATES", "StreamDecodeError",
]

CANDIDATES = ("utf-8", "cp949", "euc-kr", "cp1252", "latin-1", "utf-16", "utf-8-sig")

# The reason strings CPython 3.12 puts in the exception, and what each one means for the reader.
REASONS = {
    "invalid start byte": {
        "kind": "wrong_codec",
        "action": "identify_writer",
        "detail": "A byte that cannot begin a character in the declared codec: the bytes were "
                  "written by another codec, or the file is not text.",
    },
    "invalid continuation byte": {
        "kind": "wrong_codec",
        "action": "identify_writer",
        "detail": "A start byte arrived and the bytes after it are not the ones it announced: "
                  "usually a cut transfer or two encodings in one file.",
    },
    "unexpected end of data": {
        "kind": "truncated",
        "action": "refetch",
        "detail": "The character was begun and the bytes stopped: the payload is shorter than "
                  "the character it promised.",
    },
    "incomplete multibyte sequence": {
        "kind": "truncated",
        "action": "refetch",
        "detail": "The same cut seen by a legacy multi-byte codec.",
    },
    "truncated data": {
        "kind": "truncated",
        "action": "refetch",
        "detail": "A fixed-width codec was given fewer bytes than its unit needs.",
    },
    "illegal multibyte sequence": {
        "kind": "wrong_codec",
        "action": "identify_writer",
        "detail": "The byte pair is outside the legacy codec's table: the writer used a wider "
                  "codec, or the file holds a different language's encoding.",
    },
    "illegal encoding": {
        "kind": "corrupt",
        "action": "quarantine",
        "detail": "The bytes do not decode under the declared legacy codec at all.",
    },
    "character maps to <undefined>": {
        "kind": "corrupt",
        "action": "quarantine",
        "detail": "The single-byte table has a hole at this byte; no codec maps it, and the "
                  "writer emitted a byte its own codec leaves undefined.",
    },
}

KINDS = ("wrong_codec", "truncated", "corrupt", "unknown")

UNKNOWN = {
    "kind": "unknown",
    "action": "inspect",
    "detail": "A reason this table does not know: read the four fields and the bytes around "
              "the offset before changing anything.",
}


class Finding(NamedTuple):
    kind: str
    action: str
    codec: str
    offset: int
    end: int
    source_byte: int
    reason: str
    detail: str
    at_end: bool

    def as_dict(self) -> dict:
        return self._asdict()

    def line(self) -> str:
        return (f"{self.codec} rejected byte 0x{self.source_byte:02x} at offset {self.offset} "
                f"({self.reason}); {self.action}: {self.detail}")


class StreamDecodeError(UnicodeDecodeError):
    """A failure inside a stream, with the offset counted from the first byte of the stream."""

    def __init__(self, exc: UnicodeDecodeError, offset: int) -> None:
        super().__init__(exc.encoding, exc.object, exc.start, exc.end, exc.reason)
        self.offset = offset
        self.stream_offset = offset


def _check(exc: BaseException) -> UnicodeDecodeError:
    if not isinstance(exc, UnicodeDecodeError):
        raise TypeError(f"describe() reads a UnicodeDecodeError, not {type(exc).__name__}")
    return exc


def describe(exc: UnicodeDecodeError) -> Finding:
    """The four fields of the exception, resolved against the reason table.

    A StreamDecodeError has already worked out where the failure sits in the whole stream, so
    that position is the one reported; ``end`` is moved with it to stay the same span.
    """
    _check(exc)
    rule = REASONS.get(exc.reason, UNKNOWN)
    data = exc.object
    start = exc.start
    source_byte = data[start] if 0 <= start < len(data) else -1
    offset = getattr(exc, "stream_offset", start)
    return Finding(kind=rule["kind"], action=rule["action"], codec=exc.encoding,
                   offset=offset, end=offset + (exc.end - start), source_byte=source_byte,
                   reason=exc.reason, detail=rule["detail"], at_end=exc.end >= len(data))


def line_of(data: bytes, offset: int) -> int:
    """The 1-based line holding the byte, counted on bytes because the text has no line yet."""
    if not 0 <= offset <= len(data):
        raise ValueError("the offset is outside the data")
    return data.count(b"\n", 0, offset) + 1


def byte_probe(data: bytes, offset: int, radius: int = 12) -> dict:
    """What a human needs to see: the byte, its hex, and the bytes around it.

    A cut character fails at the first byte that is missing, which is one past the end, so that
    offset is accepted and reported with ``at_end`` set and no byte to name.
    """
    if not 0 <= offset <= len(data):
        raise ValueError("the offset is outside the data")
    start = max(0, offset - radius)
    end = min(len(data), offset + radius + 1)
    at_end = offset == len(data)
    return {"offset": offset, "byte": None if at_end else data[offset],
            "hex": None if at_end else f"0x{data[offset]:02x}",
            "window": data[start:end].hex(), "window_start": start,
            "line": line_of(data, offset), "at_end": at_end}


def try_codecs(data: bytes, candidates: Iterable[str] = CANDIDATES) -> list[dict]:
    """Every candidate, with what it returned or the reason it refused."""
    out = []
    for codec in candidates:
        try:
            text = data.decode(codec)
        except UnicodeDecodeError as exc:
            out.append({"codec": codec, "ok": False, "reason": exc.reason,
                        "offset": exc.start})
        except LookupError:
            out.append({"codec": codec, "ok": False, "reason": "no such codec", "offset": None})
        else:
            out.append({"codec": codec, "ok": True, "chars": len(text),
                        "bom": text.startswith("\ufeff")})
    return out


def choose(data: bytes, candidates: Iterable[str] = ("utf-8", "cp949", "cp1252")) -> str | None:
    """The codec to use when exactly one candidate accepts the bytes, and None otherwise.

    Two accepting candidates is the dangerous case, not the good one: those bytes are what
    mojibake looks like before anybody notices it.
    """
    passing = [row["codec"] for row in try_codecs(data, candidates) if row["ok"]]
    return passing[0] if len(passing) == 1 else None


def decode_stream(chunks: Iterable[bytes], codec: str = "utf-8") -> Iterator[str]:
    """Decode chunk by chunk, carrying the tail, and report offsets from the start of the stream.

    A chunk boundary never produces an error here; the failure carries ``offset``, the position
    in the whole stream, beside the raw ``start`` that names the byte inside the chunk.
    """
    decoder = codecs.getincrementaldecoder(codec)(errors="strict")
    position = 0
    for chunk in chunks:
        buffered = len(decoder.getstate()[0])
        try:
            text = decoder.decode(chunk)
        except UnicodeDecodeError as exc:
            raise StreamDecodeError(exc, position - buffered + exc.start) from exc
        position += len(chunk)
        if text:
            yield text
    buffered = len(decoder.getstate()[0])
    try:
        tail = decoder.decode(b"", final=True)
    except UnicodeDecodeError as exc:
        raise StreamDecodeError(exc, position - buffered + exc.start) from exc
    if tail:
        yield tail


def preserving(data: bytes, codec: str = "utf-8") -> tuple[str, bool]:
    """The lossless lossy decode: surrogateescape, and the check that every byte came back."""
    text = data.decode(codec, "surrogateescape")
    return text, text.encode(codec, "surrogateescape") == data


def analyze(function, *args, **kwargs):
    """Run a decode and describe its failure, leaving every non-Exception to its source."""
    try:
        return {"ok": True, "value": function(*args, **kwargs)}
    except UnicodeDecodeError as exc:
        return {"ok": False, "finding": describe(exc)}
    except Exception as exc:                        # noqa: BLE001 - reported, not swallowed
        return {"ok": False, "error": type(exc).__name__, "message": str(exc)[:200]}
