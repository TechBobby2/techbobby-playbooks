#!/usr/bin/env python3
"""Chunk size decides whether the failure exists, and where the offset points.

Three readers see the same bytes: a loop that decodes each chunk by itself, an incremental
decoder that carries the leftover bytes between chunks, and a text stream that reads lines.
"""
from __future__ import annotations

import io
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

RUNS = 5
CHUNKS = [1, 2, 3, 4, 5, 6, 8, 16, 64, 1024]
TEXT = "가나다라마바사아자차"                       # ten three-byte syllables
CLEAN = TEXT.encode("utf-8")
BAD_AT = 21                                          # the 22nd byte, inside the eighth syllable
DIRTY = CLEAN[:BAD_AT] + b"\x89" + CLEAN[BAD_AT:]


def naive(data: bytes, size: int) -> dict:
    """Decode every chunk on its own: the mistake that reads like a codec problem."""
    failures, first = 0, None
    for index in range(0, len(data), size):
        chunk = data[index:index + size]
        try:
            chunk.decode("utf-8")
        except UnicodeDecodeError as exc:
            failures += 1
            if first is None:
                first = {"chunk_index": index // size, "chunk_offset": index,
                         "start": exc.start, "absolute": index + exc.start,
                         "reason": exc.reason}
    return {"size": size, "chunks": (len(data) + size - 1) // size, "failures": failures,
            "first": first}


def incremental(data: bytes, size: int) -> dict:
    """codecs.getincrementaldecoder: keeps the tail, so a boundary costs nothing."""
    import codecs
    decoder = codecs.getincrementaldecoder("utf-8")()
    consumed, first, errors = 0, None, 0
    for index in range(0, len(data), size):
        chunk = data[index:index + size]
        pending = decoder.getstate()[0]
        try:
            decoder.decode(chunk)
        except UnicodeDecodeError as exc:
            errors += 1
            if first is None:
                first = {"chunk_index": index // size, "buffered_before": len(pending),
                         "start": exc.start,
                         "absolute": index - len(pending) + exc.start,
                         "reason": exc.reason}
            break
        consumed += len(chunk)
    return {"size": size, "errors": errors, "first": first, "consumed": consumed}


def reader(data: bytes) -> dict:
    """io.TextIOWrapper: what readline() gives you, and where it says the bad byte is."""
    stream = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8")
    lines = 0
    try:
        while True:
            line = stream.readline()
            if not line:
                break
            lines += 1
    except UnicodeDecodeError as exc:
        return {"lines_before": lines, "start": exc.start, "end": exc.end,
                "reason": exc.reason, "object_len": len(exc.object),
                "absolute": min(exc.start, len(data) - 1),
                "offset_from_chunk": exc.start}
    return {"lines_before": lines, "start": None, "end": None, "reason": None,
            "object_len": None, "absolute": None, "offset_from_chunk": None}


def main() -> None:
    record = {"runs_each": RUNS, "sizes": CHUNKS, "clean_bytes": len(CLEAN),
              "dirty_bytes": len(DIRTY), "bad_offset": BAD_AT, "dirty_hex": DIRTY.hex(),
              "naive_clean": [], "naive_dirty": [], "incremental_dirty": [],
              "incremental_clean": [], "reader_dirty": reader(DIRTY),
              "reader_clean": reader(CLEAN)}
    for size in CHUNKS:
        record["naive_clean"].append(naive(CLEAN, size))
        record["naive_dirty"].append(naive(DIRTY, size))
        record["incremental_dirty"].append(incremental(DIRTY, size))
        record["incremental_clean"].append(incremental(CLEAN, size))
    for row in record["naive_clean"]:
        print(f"chunk {row['size']:>4}: clean payload, {row['failures']:>2}/{row['chunks']:>2} "
              f"chunks fail")
    for row, inc in zip(record["naive_dirty"], record["incremental_dirty"]):
        print(f"chunk {row['size']:>4}: dirty payload, naive {row['failures']:>2}/{row['chunks']:>2}"
              f" first abs {row['first']['absolute'] if row['first'] else '-'}, "
              f"incremental {inc['errors']} first abs "
              f"{inc['first']['absolute'] if inc['first'] else '-'}")
    print("reader:", record["reader_dirty"])
    textprobe.write("03_chunks.json", record)


if __name__ == "__main__":
    main()
