"""Pending-task referrers: 2 cells x 35 fresh interpreters.

queue_cycle   a task whose coroutine made its own Queue() and awaits queue.get()
sleep_timer   a task awaiting asyncio.sleep(10), whose TimerHandle the loop holds

Records what holds the pending task object in each case, so the article can name the exact
reference path instead of an inferred one.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
CHILD = HERE / "pending_case.py"
OUT = HERE.parent / "results" / "08_pending_refs.json"
RUNS_EACH = 35
CELLS = ("queue_cycle", "sleep_timer")


def run_cell(cell: str) -> dict:
    done = subprocess.run([sys.executable, str(CHILD), cell], capture_output=True, text=True,
                          timeout=60)
    if done.returncode != 0:
        raise SystemExit(f"pending_case {cell} exited {done.returncode}: {done.stderr[-500:]}")
    return json.loads([line for line in done.stdout.splitlines() if line.strip()][-1])


def summary(runs: list[dict]) -> dict:
    first = runs[0]
    keys = [key for key in first if key != "cell"]
    out = {"runs": len(runs)}
    for key in keys:
        out[key] = first[key]
    out["all_runs_match"] = {key: all(run[key] == first[key] for run in runs) for key in keys}
    return out


def main() -> None:
    cells = {}
    for cell in CELLS:
        runs = [run_cell(cell) for _ in range(RUNS_EACH)]
        cells[cell] = {"summary": summary(runs), "runs": runs}
        s = cells[cell]["summary"]
        print(cell, "direct", s["direct_referrer_names"], "future refs",
              s["future_referrer_kinds"], "getters", s["held_by_getters"],
              "heap", s["heap_handle_kind"], "alive after gc", s["alive_after_del_and_gc"],
              "match", all(s["all_runs_match"].values()))
    OUT.write_text(json.dumps({"runs_each": RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
