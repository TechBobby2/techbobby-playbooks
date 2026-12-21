"""Run the 128 MB, 8 MB stack, arenas-uncapped cell again and count its arena heaps.

    python3 probes/07_arena_heaps.py       # writes results/07_arena_heaps.json

The cell as_arena_default_128m_8m was not stable in its first seven runs (13 threads six
times, 5 once).  This probe repeats the same worker cell 14 more times and records, per
run, how many threads started and how many anonymous PROT_NONE mappings of at least
32 MiB (the heap a glibc arena reserves) the worker held afterwards.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
WORKER = HERE / "worker.py"
OUT = RESULTS / "07_arena_heaps.json"
CELL = "as_arena_default_128m_8m"
RUNS = 14

sys.path.insert(0, str(HERE))
import cells  # noqa: E402


def run_once() -> dict:
    cell = cells.BY_NAME[CELL]
    env = dict(os.environ)
    if cell.get("arena_max") is not None:
        env["MALLOC_ARENA_MAX"] = str(cell["arena_max"])
    else:
        env.pop("MALLOC_ARENA_MAX", None)
    done = subprocess.run([sys.executable, str(WORKER), CELL], env=env,
                          capture_output=True, text=True, timeout=240)
    if done.returncode != 0:
        raise SystemExit(f"worker exited {done.returncode}: {done.stderr[-400:]}")
    line = [row for row in done.stdout.splitlines() if row.strip().startswith("{")][-1]
    record = json.loads(line)
    return {"created": record["created"], "arena_heaps_after": record["arena_heaps_after"],
            "arena_heap_kb_after": record["arena_heap_kb_after"],
            "delta_kb": record["delta_kb"], "vmsize_kb_before": record["vmsize_kb_before"],
            "vmsize_kb_after": record["vmsize_kb_after"],
            "error_message": record.get("error_message"),
            "uid_threads_before": record["uid_threads_before"]}


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    for index, run in enumerate(runs, start=1):
        print(f"{index:2} created={run['created']:2d} heaps={run['arena_heaps_after']} "
              f"delta={run['delta_kb']} kB")
    by_created: dict[str, int] = {}
    for run in runs:
        key = str(run["created"])
        by_created[key] = by_created.get(key, 0) + 1
    with_heap = [run for run in runs if run["arena_heaps_after"] > 0]
    without_heap = [run for run in runs if run["arena_heaps_after"] == 0]
    summary = {
        "runs": len(runs), "cell": CELL,
        "by_created": by_created,
        "with_heap": len(with_heap), "without_heap": len(without_heap),
        "with_heap_created": sorted({run["created"] for run in with_heap}),
        "without_heap_created": sorted({run["created"] for run in without_heap}),
        "heap_runs": [{"created": run["created"], "heaps": run["arena_heaps_after"],
                       "delta_kb": run["delta_kb"]} for run in with_heap],
        "no_heap_delta_kb": sorted({run["delta_kb"] for run in without_heap}),
        "heap_delta_kb": sorted({run["delta_kb"] for run in with_heap}),
        "stable": len(by_created) == 1,
    }
    payload = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "summary": summary,
               "runs": runs}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {json.dumps(summary, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
