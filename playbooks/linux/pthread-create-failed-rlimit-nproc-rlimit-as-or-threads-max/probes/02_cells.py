"""Run every cell in probes/cells.py seven times, one fresh worker process per run.

    python3 probes/02_cells.py            # all cells
    python3 probes/02_cells.py nproc      # only the named groups, merged into the record

Writes results/02_cells.json: each cell keeps all its runs and a summary (median and range,
plus whether the run-to-run outcome was identical).
"""
from __future__ import annotations

import json
import os
import pathlib
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
WORKER = HERE / "worker.py"
OUT = RESULTS / "02_cells.json"
RUNS_EACH = 7

sys.path.insert(0, str(HERE))
import cells  # noqa: E402

NUMERIC = ("created", "uid_threads_before", "uid_threads_after", "threads_before",
           "threads_after", "threads_after_free", "threads_after_recover", "vmsize_kb_before",
           "vmsize_kb_after", "vmsize_kb_after_free", "delta_kb", "delta_per_thread_kb",
           "maps_before", "maps_after", "maps_per_thread", "duration_ms", "action_ms",
           "freed", "recovered", "returncode", "stderr_lines", "retry_lines",
           "pthread_return", "bash_limit", "stack_after",
           "arena_heaps_before", "arena_heaps_after", "arena_heap_kb_after")
IDENTITY = ("error_type", "error_message", "errno", "action", "action_error_type",
            "action_error_message", "action_errno", "action_result", "recover_error_type",
            "recover_error_message", "stdout", "stderr_text", "bash_command")


def run_cell(cell: dict) -> dict:
    env = dict(os.environ)
    if cell.get("arena_max") is not None:
        env["MALLOC_ARENA_MAX"] = str(cell["arena_max"])
    else:
        env.pop("MALLOC_ARENA_MAX", None)
    done = subprocess.run([sys.executable, str(WORKER), cell["name"]], env=env,
                          capture_output=True, text=True, timeout=240)
    if done.returncode != 0:
        raise SystemExit(f"{cell['name']} worker exited {done.returncode}: "
                         f"{done.stderr[-400:]}")
    line = [row for row in done.stdout.splitlines() if row.strip().startswith("{")][-1]
    return json.loads(line)


def summarize(runs: list[dict]) -> dict:
    summary: dict = {"runs": len(runs)}
    for key in NUMERIC:
        values = [run[key] for run in runs if run.get(key) is not None]
        if values:
            summary[key] = {"median": statistics.median(values), "min": min(values),
                            "max": max(values)}
    for key in IDENTITY:
        values = [run.get(key) for run in runs]
        if any(value is not None for value in values):
            distinct = []
            for value in values:
                if value not in distinct:
                    distinct.append(value)
            summary[key] = values[0] if len(distinct) == 1 else distinct
    core = [(run.get("created"), run.get("error_type"), run.get("error_message"),
             run.get("action"), run.get("action_error_type")) for run in runs]
    summary["stable"] = len(set(core)) == 1
    return summary


def main() -> None:
    groups = sys.argv[1:]
    cells_wanted = {name for name in groups if name in cells.BY_NAME}
    groups = [name for name in groups if name not in cells.BY_NAME]
    selected = [cell for cell in cells.CELLS if not groups and not cells_wanted
                or cell["group"] in groups or cell["name"] in cells_wanted]
    record = {}
    previous_meta: dict = {}
    if OUT.exists() and (groups or cells_wanted):
        previous = json.loads(OUT.read_text(encoding="utf-8"))
        record = previous.get("cells", {})
        previous_meta = previous.get("meta", {})
    started = previous_meta.get("started") or time.strftime("%Y-%m-%dT%H:%M:%S")
    for cell in selected:
        runs = []
        for index in range(RUNS_EACH):
            runs.append(run_cell(cell))
        summary = summarize(runs)
        record[cell["name"]] = {"group": cell["group"], "desc": cell["desc"],
                                "settings": {key: cell.get(key) for key in
                                             ("nproc", "as_limit", "stack", "arena_max",
                                              "cap", "value") if cell.get(key) is not None},
                                "runs": runs, "summary": summary}
        created = summary.get("created", {}).get("median")
        print(f"{cell['name']:28s} created={created} stable={summary['stable']} "
              f"error={summary.get('error_type')} action={summary.get('action')} "
              f"dur={summary.get('duration_ms', {}).get('median', 0):.1f}ms"
              f" heaps={summary.get('arena_heaps_after')}")
    payload = {"meta": {"runs_each": RUNS_EACH, "started": started,
                        "finished": previous_meta.get("finished") or time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "python": sys.version.split()[0], "cells": len(record)},
               "cells": record}
    if previous_meta:
        payload["meta"]["rerecorded_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        payload["meta"]["rerecorded"] = [cell["name"] for cell in selected]
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(record)} cells)")


if __name__ == "__main__":
    main()
