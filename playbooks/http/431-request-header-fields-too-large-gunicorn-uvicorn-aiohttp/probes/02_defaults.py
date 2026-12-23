"""Default profiles x four dimensions, 7 runs each: where each server draws the line."""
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
PROFILES = common.DEFAULT_PROFILES
HI = {"line": 200_000, "field": 1_000_000, "count": 20_000, "total": 2_000_000}
LO = {"line": 50, "field": 50, "count": 5, "total": 2000}

DESCRIPTIONS = {
    "line": "request line bytes, CRLF excluded: GET <target> HTTP/1.1",
    "field": "one header field line bytes, CRLF excluded: X-Test: <value>",
    "count": "header fields, the Host header included",
    "total": "whole request bytes with ~1 KB headers",
}


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells = {}
    for profile in PROFILES:
        with common.Server(profile) as server:
            for dim in common.DIMENSIONS:
                runs = []
                statuses = []
                capped_runs = 0
                for _ in range(RUNS):
                    found = common.search_boundary(server.port, dim, LO[dim], HI[dim])
                    runs.append(common.derived(dim, found["axis"]) if found["axis"] is not None
                                else None)
                    statuses.append(found["status"])
                    capped_runs += 1 if found.get("capped") else 0
                counts = collections.Counter(runs)
                boundary, freq = counts.most_common(1)[0]
                cells[f"{profile}.{dim}"] = {
                    "profile": profile, "dimension": dim, "what": DESCRIPTIONS[dim],
                    "runs": runs, "boundary": boundary, "identical_runs": freq,
                    "first_reject_status": next((s for s in statuses if s is not None), None),
                    "capped": capped_runs == RUNS, "cap": HI[dim],
                }
                print(f"{profile:26s} {dim:6s} boundary={str(boundary):>9} runs={runs} "
                      f"status={statuses[0]} capped={capped_runs}")
    record = {"meta": {"profiles": len(PROFILES), "dimensions": len(common.DIMENSIONS),
                       "cells": len(cells), "runs_each": RUNS,
                       "runs_total": len(cells) * RUNS},
              "cells": cells}
    (RESULTS / "02_defaults.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 02_defaults.json")


if __name__ == "__main__":
    main()
