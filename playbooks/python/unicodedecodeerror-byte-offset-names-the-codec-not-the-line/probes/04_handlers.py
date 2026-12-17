#!/usr/bin/env python3
"""Seven error handlers against one payload: what each keeps, what it merges, what round-trips."""
from __future__ import annotations

import io
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

RUNS = 5
PAYLOAD = b"key=\x89\x8a;name=" + "가".encode("utf-8") + b";tail=\xff"
HANDLERS = ["strict", "replace", "ignore", "backslashreplace", "namereplace", "surrogateescape",
            "xmlcharrefreplace"]


def escaped(text: str) -> str:
    return text.encode("unicode_escape").decode("ascii")


def writable(text: str) -> str:
    """Writing the result back out as UTF-8, which is what the next step in a pipeline does."""
    buffer = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    try:
        buffer.write(text)
        buffer.flush()
    except UnicodeEncodeError as exc:
        return f"{type(exc).__name__}: {exc.reason}"
    return "ok"


def attempt(handler: str) -> dict:
    try:
        text = PAYLOAD.decode("utf-8", handler)
    except (UnicodeDecodeError, LookupError, TypeError) as exc:
        return {"handler": handler, "raised": type(exc).__name__,
                "message": str(exc)[:120], "chars": None, "round_trips": None,
                "replacement_chars": None, "merged": None, "text": None,
                "write_strict": None}
    round_trip = None
    try:
        round_trip = text.encode("utf-8", handler) == PAYLOAD
    except (UnicodeEncodeError, LookupError, TypeError):
        round_trip = False
    return {"handler": handler, "raised": None, "message": None, "chars": len(text),
            "round_trips": round_trip,
            "replacement_chars": sum(1 for char in text if char == "\ufffd"),
            "merged": text.count("\ufffd") > 0,
            "text": escaped(text), "write_strict": writable(text)}


def collision() -> dict:
    """Two different keys, one string: what a lossy handler does to a dictionary built from it."""
    left, right = b"user=\x89", b"user=\x8a"
    out = {"left_hex": left.hex(), "right_hex": right.hex()}
    for handler in ("replace", "ignore", "backslashreplace", "surrogateescape"):
        decoded = [left.decode("utf-8", handler), right.decode("utf-8", handler)]
        out[handler] = {"left": escaped(decoded[0]), "right": escaped(decoded[1]),
                        "same_string": decoded[0] == decoded[1],
                        "dict_len": len(dict.fromkeys(decoded))}
    return out


def main() -> None:
    rows = []
    for handler in HANDLERS:
        cells = [attempt(handler) for _ in range(RUNS)]
        same = all({k: cell[k] for k in ("raised", "chars", "round_trips")} ==
                   {k: cells[0][k] for k in ("raised", "chars", "round_trips")}
                   for cell in cells)
        row = dict(cells[0])
        row["runs_identical"] = same
        rows.append(row)
        print(f"{handler:18} raised={row['raised']!s:20} chars={row['chars']!s:5} "
              f"round_trip={row['round_trips']!s:5} fffd={row['replacement_chars']!s:5} "
              f"write={row['write_strict']}")
    record = {"runs_each": RUNS, "payload_hex": PAYLOAD.hex(), "payload_bytes": len(PAYLOAD),
              "handlers": rows, "collision": collision(),
              "consistent": all(row["runs_identical"] for row in rows)}
    textprobe.write("04_handlers.json", record)
    print("collision:", record["collision"])


if __name__ == "__main__":
    main()
