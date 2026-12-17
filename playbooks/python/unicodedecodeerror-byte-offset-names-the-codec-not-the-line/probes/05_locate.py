#!/usr/bin/env python3
"""A 200 KB log with one bad byte: where the text reader says it is, and where it is.

The stream reads through an 8 KiB buffer, so the offset in the exception is an offset inside the
buffer that was being decoded, not inside the file. The line number is computed the only way that
works on bytes: count the newlines before the bad offset.
"""
from __future__ import annotations

import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

RUNS = 5
LINES = 4000
BAD_LINE = 2468
SCRATCH = HERE.parent / "scratch"


def build(path: pathlib.Path) -> tuple[int, int]:
    rows = []
    for number in range(1, LINES + 1):
        stamp = f"2026-12-17T06:{number % 60:02d}:00"
        body = f' {stamp} INFO order="{number:05d}" status=ok'
        if number == BAD_LINE:
            rows.append(body.encode("ascii") + b" note=\x89\n")
        else:
            rows.append(body.encode("ascii") + b"\n")
    data = b"".join(rows)
    path.write_bytes(data)
    return len(data), data.index(b"\x89")


def text_reader(path: pathlib.Path) -> dict:
    lines = 0
    with path.open("r", encoding="utf-8") as handle:
        try:
            for _line in handle:
                lines += 1
        except UnicodeDecodeError as exc:
            try:
                cookie = handle.tell()
            except OSError as tell_error:
                cookie = f"{type(tell_error).__name__}: {tell_error}"
            return {"lines_before": lines, "start": exc.start, "end": exc.end,
                    "reason": exc.reason, "object_len": len(exc.object),
                    "buffer_size": getattr(handle, "_CHUNK_SIZE", None),
                    "cookie": cookie, "lineno_attribute": hasattr(handle, "lineno")}
    return {"lines_before": lines, "start": None, "end": None, "reason": None,
            "object_len": None, "buffer_size": None, "cookie": None,
            "line_of_bad_instance": None, "lineno_attribute": hasattr(handle, "lineno")}


def binary_locate(path: pathlib.Path) -> dict:
    """The route that names the line: bytes first, offset from the exception, newlines counted."""
    data = path.read_bytes()
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        try:
            data.decode("utf-8")
            found = None
        except UnicodeDecodeError as exc:
            found = {"start": exc.start, "end": exc.end, "reason": exc.reason,
                     "line": data.count(b"\n", 0, exc.start) + 1,
                     "context": data[max(0, exc.start - 12):exc.start + 12].hex(),
                     "byte": data[exc.start]}
        times.append((time.perf_counter() - start) * 1000)
    found["ms"] = textprobe.summary(times)
    return found


def carry_probe(directory: pathlib.Path) -> dict:
    """A character split across the 8 KiB boundary: the object grows by the bytes that were held.

    The stream decodes one chunk at a time and keeps an unfinished character for the next one,
    so the piece handed to the decoder is the chunk plus those bytes. Each row places one bad
    byte right after a syllable that straddles the boundary, and records what the exception
    says about a piece that is longer than the chunk.
    """
    path = directory / "carry.log"
    rows = []
    for carried in (0, 1, 2):
        syllable = "\uac00".encode("utf-8")
        data = (b"a" * (8192 - carried) + syllable[:carried] + syllable[carried:]
                + b"\x89" + b"z" * 8191 + b"y" * 40)
        path.write_bytes(data)
        chunk_start = 8192 - carried
        with path.open("r", encoding="utf-8") as handle:
            try:
                for _line in handle:
                    pass
            except UnicodeDecodeError as exc:
                rows.append({"carried": carried, "object_len": len(exc.object),
                             "start": exc.start, "end": exc.end, "reason": exc.reason,
                             "buffer_size": getattr(handle, "_CHUNK_SIZE", None),
                             "chunk_start": chunk_start,
                             "absolute": chunk_start + exc.start,
                             "byte_at_absolute": data[chunk_start + exc.start],
                             "object_head": exc.object[:4].hex(),
                             "held_by_decoder": carried})
    return {"chunk": 8192, "path": path.name, "rows": rows}


def scan_all_bad(path: pathlib.Path) -> dict:
    """Walk the file: each failure names one offset, and the decode resumes past those bytes."""
    data = path.read_bytes()
    offsets, position, started = [], 0, time.perf_counter()
    while position < len(data):
        try:
            data[position:].decode("utf-8")
            break
        except UnicodeDecodeError as exc:
            absolute = position + exc.start
            offsets.append(absolute)
            position = absolute + max(1, exc.end - exc.start)
    elapsed = (time.perf_counter() - started) * 1000
    return {"bad_offsets": offsets[:8], "count": len(offsets), "ms": round(elapsed, 3)}


def main() -> None:
    SCRATCH.mkdir(exist_ok=True)
    path = SCRATCH / "orders-2026-12-17.log"
    size, bad_offset = build(path)
    text = text_reader(path)
    binary = binary_locate(path)
    scan = scan_all_bad(path)
    carry = carry_probe(SCRATCH)
    record = {"runs_each": RUNS, "lines": LINES, "file_bytes": size, "bad_offset": bad_offset,
              "bad_line": BAD_LINE, "text_reader": text, "binary_locate": binary,
              "scan": scan, "carry": carry}
    textprobe.write("05_locate.json", record)
    print(f"file {size:,} bytes, {LINES} lines, bad byte at {bad_offset} on line {BAD_LINE}")
    print("text reader:", text)
    print("binary:", binary)
    print("scan:", scan)
    for row in carry["rows"]:
        print(f"carried {row['carried']}: object {row['object_len']}, start {row['start']}, "
              f"absolute {row['absolute']}")


if __name__ == "__main__":
    main()
