"""uvicorn --http h11: the 16 KiB limit is on the buffered, incomplete request, not on size."""
from __future__ import annotations

import collections
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

RUNS = 7
CHUNKS = (4096, 8192, 16384)
SINGLE = (32768, 49152, 65536, 98304, 131072, 163840)
FLAG = 65536


def drip_axis(port: int, chunk: int, dimension: str, lo: int, hi: int) -> int | None:
    """Largest axis value sent in `chunk`-byte pieces that still gets 200."""
    build = common.BUILDERS[dimension]
    if common.drip(port, build(lo), chunk)["status"] != 200:
        return None
    ok, bad = lo, hi
    if common.drip(port, build(hi), chunk)["status"] == 200:
        return hi
    while ok + 1 < bad:
        mid = (ok + bad) // 2
        if common.drip(port, build(mid), chunk)["status"] == 200:
            ok = mid
        else:
            bad = mid
    return ok


def total_from(dimension: str, axis: int) -> int:
    """Whole request bytes for the axis values the drip builders produce."""
    if dimension == "line":
        return axis + 27          # GET /<path> HTTP/1.1 CRLF + Host + blank
    if dimension == "field":
        return axis + 37          # request line + Host + 'X-Test: ' + value + CRLF CRLF
    return axis


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells = {}
    with common.Server("uvicorn_h11") as server:
        for chunk in CHUNKS:
            dims = ("line", "field", "total") if chunk == 4096 else ("total",)
            for dim in dims:
                hi = 200_000 if dim != "total" else 400_000
                runs = [total_from(dim, drip_axis(server.port, chunk, dim, 100, hi) or 0)
                        for _ in range(RUNS)]
                counts = collections.Counter(runs)
                boundary, freq = counts.most_common(1)[0]
                cells[f"drip.{chunk}.{dim}"] = {
                    "chunk": chunk, "dimension": dim, "runs": runs, "boundary": boundary,
                    "identical_runs": freq}
                print(f"drip chunk={chunk:5d} {dim:5s} boundary total={boundary} runs={runs}")
        for size in SINGLE:
            payload = common.raw_total(size)
            runs = [common.send_and_read(server.port, payload)["status"] for _ in range(RUNS)]
            cells[f"single.{len(payload)}"] = {
                "bytes": len(payload), "runs": runs,
                "accepted_runs": sum(1 for status in runs if status == 200),
                "rejected_runs": sum(1 for status in runs if status == 400)}
            print(f"single write bytes={len(payload):7d} accepted {runs.count(200)}/{RUNS} {runs}")
    with common.Server("uvicorn_h11", extra=["--h11-max-incomplete-event-size", str(FLAG)]) as server:
        for chunk in (4096, 8192):
            runs = []
            for _ in range(RUNS):
                axis = drip_axis(server.port, chunk, "total", 1000, 400_000)
                runs.append(axis)
            counts = collections.Counter(runs)
            boundary, freq = counts.most_common(1)[0]
            cells[f"flag{FLAG}.drip.{chunk}.total"] = {
                "chunk": chunk, "flag": FLAG, "runs": runs, "boundary": boundary,
                "identical_runs": freq}
            print(f"flag={FLAG} chunk={chunk} boundary={boundary} runs={runs}")
    record = {"meta": {"runs_each": RUNS, "chunks": list(CHUNKS), "single_sizes": len(SINGLE),
                       "flag": FLAG, "cells": len(cells)},
              "cells": cells}
    (RESULTS / "03_h11.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 03_h11.json")


if __name__ == "__main__":
    main()
