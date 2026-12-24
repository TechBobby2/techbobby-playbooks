"""Per-call cost of the check: depth_now(), classify() and repr_list_estimate().

classify() calls failure_depth(exc) when the message carries no suffix, and failure_depth
walks the traceback, so classify() is timed twice: on a message-only RecursionError (no
traceback, the fast path) and on a RecursionError actually raised by pure-Python recursion
at limits 1,000, 10,000 and 100,000 (the walk scales with the failure depth). The exception
is raised once before timing and reused for every call.

    python3 probes/08_budget.py    # writes results/08_budget.json
"""
from __future__ import annotations

import math
import statistics

from common import last_json, run_py, save

SESSIONS = 3
ROUNDS = 15
BATCH = 200

# (cell, limit passed to setrecursionlimit (0 = default, no raise), batch per round)
CELLS = [
    ("depth_now", 0, BATCH),
    ("classify_message", 0, BATCH),
    ("classify_raised_1000", 1000, 100),
    ("classify_raised_10000", 10000, 100),
    ("classify_raised_100000", 100000, 20),
    ("repr_list_estimate", 0, BATCH),
]

COST_CODE = """import json, sys, time
sys.path.insert(0, {sandbox!r})
import recurguard
ROUNDS = {rounds}
BATCH = {batch}
CELL = {cell!r}
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
META = {{}}
if CELL == "depth_now":
    def call():
        return recurguard.depth_now()
elif CELL == "classify_message":
    EXC = RecursionError("maximum recursion depth exceeded")
    def call():
        return recurguard.classify(EXC)
    META = {{"failure_depth": recurguard.failure_depth(EXC), "cause": recurguard.classify(EXC)}}
elif CELL.startswith("classify_raised"):
    def probe(n=0):
        return probe(n + 1)
    try:
        probe()
    except RecursionError as exc:
        EXC = exc
    def call():
        return recurguard.classify(EXC)
    META = {{"failure_depth": recurguard.failure_depth(EXC), "cause": recurguard.classify(EXC)}}
else:
    def call():
        return recurguard.repr_list_estimate()
samples = []
for _ in range(ROUNDS):
    start = time.perf_counter_ns()
    for _ in range(BATCH):
        call()
    samples.append((time.perf_counter_ns() - start) / 1000.0 / BATCH)
print(json.dumps({{"samples_us": samples, "meta": META}}))
"""


def p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def main() -> None:
    import pathlib
    sandbox = str(pathlib.Path(__file__).resolve().parent.parent / "sandbox")
    cells = {}
    for cell, limit, batch in CELLS:
        samples_us: list[float] = []
        session_medians: list[float] = []
        cell_meta: dict = {}
        for _ in range(SESSIONS):
            result = run_py(COST_CODE.format(sandbox=sandbox, rounds=ROUNDS, batch=batch,
                                             cell=cell, limit=limit), timeout=600)
            data = last_json(result["stdout"]) or {"samples_us": [], "meta": {}}
            values = data["samples_us"]
            cell_meta = data.get("meta", {})
            samples_us.extend(values)
            session_medians.append(statistics.median(values))
        record = {
            "samples_us": samples_us,
            "median_us": statistics.median(samples_us),
            "p95_us": p95(samples_us),
            "min_us": min(samples_us), "max_us": max(samples_us),
            "session_low_us": min(session_medians), "session_high_us": max(session_medians),
            "samples": len(samples_us),
            "batch": batch,
            "limit": limit,
            "failure_depth": cell_meta.get("failure_depth"),
            "cause": cell_meta.get("cause"),
        }
        cells[cell] = record
        print(f"{cell:22} median={record['median_us']:8.3f} us p95={record['p95_us']:8.3f} "
              f"range={record['min_us']:.3f}-{record['max_us']:.3f} "
              f"sessions={record['session_low_us']:.3f}-{record['session_high_us']:.3f} "
              f"batch={batch} depth={record['failure_depth']} cause={record['cause']}")

    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "batch": BATCH,
                        "batch_by_cell": {name: batch for name, _limit, batch in CELLS},
                        "samples_each": SESSIONS * ROUNDS,
                        "samples_total": len(cells) * SESSIONS * ROUNDS},
               "cells": cells}
    save("08_budget.json", payload)
    print("saved 08_budget.json")


if __name__ == "__main__":
    main()
