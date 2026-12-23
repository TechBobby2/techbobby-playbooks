"""Changing one setting per cell: which flag moves which boundary, and which flag is ignored."""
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

# name -> (profile, extra args, aio kwargs, dimension, lo, hi, what changed)
CELLS = {
    "gunicorn_line_8190": ("gunicorn", ["--limit-request-line", "8190"], None, "line",
                           50, 100_000, "--limit-request-line 8190"),
    "gunicorn_line_0": ("gunicorn", ["--limit-request-line", "0"], None, "line",
                        50, 2_000_000, "--limit-request-line 0"),
    "gunicorn_line_9000": ("gunicorn", ["--limit-request-line", "9000"], None, "line",
                           50, 100_000, "--limit-request-line 9000"),
    "gunicorn_field_16384": ("gunicorn", ["--limit-request-field_size", "16384"], None,
                             "field", 50, 100_000, "--limit-request-field_size 16384"),
    "gunicorn_field_0": ("gunicorn", ["--limit-request-field_size", "0"], None, "field",
                         50, 100_000, "--limit-request-field_size 0"),
    "gunicorn_fields_200": ("gunicorn", ["--limit-request-fields", "200"], None, "count",
                            5, 5000, "--limit-request-fields 200"),
    "gunicorn_fields_300": ("gunicorn", ["--limit-request-fields", "300"], None, "count",
                            5, 5000, "--limit-request-fields 300"),
    "uvworker_line_100": ("gunicorn_uvicorn_worker", ["--limit-request-line", "100"], None,
                          "line", 50, 100_000, "-k uvicorn.workers.UvicornWorker "
                          "--limit-request-line 100"),
    "uvworker_field_100": ("gunicorn_uvicorn_worker", ["--limit-request-field_size", "100"],
                           None, "field", 50, 300_000,
                           "-k uvicorn.workers.UvicornWorker --limit-request-field_size 100"),
    "aiohttp_line_16384": ("aiohttp", None, {"max_line_size": 16384}, "line",
                           50, 60_000, "AppRunner max_line_size=16384"),
    "aiohttp_field_16384": ("aiohttp", None, {"max_field_size": 16384}, "field",
                            50, 60_000, "AppRunner max_field_size=16384"),
    "aiohttp_headers_256": ("aiohttp", None, {"max_headers": 256}, "count",
                            5, 1000, "AppRunner max_headers=256"),
}


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells = {}
    for name, (profile, extra, aio_kwargs, dim, lo, hi, change) in CELLS.items():
        with common.Server(profile, extra=extra, aio_kwargs=aio_kwargs) as server:
            runs, statuses, capped = [], [], 0
            for _ in range(RUNS):
                found = common.search_boundary(server.port, dim, lo, hi)
                runs.append(common.derived(dim, found["axis"]) if found["axis"] is not None
                            else None)
                statuses.append(found["status"])
                capped += 1 if found.get("capped") else 0
            counts = collections.Counter(runs)
            boundary, freq = counts.most_common(1)[0]
            cells[name] = {"profile": profile, "dimension": dim, "change": change,
                           "runs": runs, "boundary": boundary, "identical_runs": freq,
                           "capped": capped == RUNS, "cap": hi,
                           "first_reject_status": next((s for s in statuses if s), None)}
            print(f"{name:22s} {dim:6s} boundary={str(boundary):>9} capped={capped} runs={runs}")
    record = {"meta": {"cells": len(cells), "runs_each": RUNS,
                       "runs_total": len(cells) * RUNS}, "cells": cells}
    (RESULTS / "04_tuning.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 04_tuning.json")


if __name__ == "__main__":
    main()
