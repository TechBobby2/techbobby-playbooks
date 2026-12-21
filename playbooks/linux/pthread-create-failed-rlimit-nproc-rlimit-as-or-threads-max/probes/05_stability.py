"""Thirty more runs of six headline cells, compared with the seven-run record.

    python3 probes/05_stability.py    # writes results/05_stability.json
"""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
WORKER = HERE / "worker.py"
OUT = RESULTS / "05_stability.json"

sys.path.insert(0, str(HERE))
import cells  # noqa: E402

HEADLINE = ("nproc_default", "nproc_32", "as_128m_stack_8m", "as_128m_stack_1m",
            "path_fork", "path_pthread_ctypes")
EXTRA = 30


def run_cell(cell: dict) -> dict:
    import os
    env = dict(os.environ)
    if cell.get("arena_max") is not None:
        env["MALLOC_ARENA_MAX"] = str(cell["arena_max"])
    else:
        env.pop("MALLOC_ARENA_MAX", None)
    done = subprocess.run([sys.executable, str(WORKER), cell["name"]], env=env,
                          capture_output=True, text=True, timeout=240)
    if done.returncode != 0:
        raise SystemExit(f"{cell['name']} worker exited {done.returncode}: {done.stderr[-300:]}")
    line = [row for row in done.stdout.splitlines() if row.strip().startswith("{")][-1]
    return json.loads(line)


def main() -> None:
    base = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))["cells"]
    out = {"extra_runs": EXTRA, "cells": {}}
    total = 0
    stable = 0
    max_created_delta = 0
    for name in HEADLINE:
        cell = cells.BY_NAME[name]
        extra = [run_cell(cell) for _ in range(EXTRA)]
        total += len(extra)
        created = [run["created"] for run in extra]
        base_created = base[name]["summary"]["created"]["median"]
        deltas = [abs(value - base_created) for value in created]
        max_created_delta = max(max_created_delta, max(deltas))
        same = len({(run["created"], run["error_type"], run["error_message"],
                     run.get("action"), run.get("pthread_return")) for run in extra}) == 1
        stable += 1 if same else 0
        out["cells"][name] = {
            "extra": {"runs": len(extra), "created": {"median": statistics.median(created),
                                                      "min": min(created), "max": max(created)},
                      "stable": same,
                      "duration_ms": {"median": statistics.median([r.get("duration_ms", r.get("action_ms", 0.0)) for r in extra])}},
            "base_created": base_created,
            "max_created_delta": max(deltas),
        }
        print(f"{name:24s} extra created={statistics.median(created)} [{min(created)}-"
              f"{max(created)}] base={base_created} stable={same}")
    out["summary"] = {"cells": len(HEADLINE), "total": total, "stable": stable,
                      "max_created_delta": max_created_delta}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"stability: {total} extra runs, {stable}/{len(HEADLINE)} stable, "
          f"max created delta {max_created_delta}")


if __name__ == "__main__":
    main()
