"""How long json.loads() takes before it raises: at the first character or at the last.

Each cell is timed in three separate interpreter sessions, fifteen rounds per session. A
round times a batch of calls with time.perf_counter_ns() and divides by the batch size, so a
refusal at char 0 (about two microseconds per call) is measured over a batch thousands of
calls long instead of one reading that the clock's step is close to. The record keeps the
median, the 95th percentile, the smallest and largest round, the three session medians and
their spread, and the smallest step seen between two consecutive clock reads.

    python3 probes/08_timing.py   -> results/08_timing.json
"""
from __future__ import annotations

import json
import math
import pathlib
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402

SIZES = {"small": 1000, "medium": 8000, "large": 32000}
CONDITIONS = ("valid", "error_at_end", "error_at_start")
SESSIONS = 3
ROUNDS = 15
TARGET_ROUND_MS = 2.0
BATCH_CAP = 2000


def make_valid(n: int) -> str:
    items = ",".join('{"id": %d, "name": "item %d"}' % (i, i) for i in range(n))
    return "[" + items + "]"


def build(n: int) -> dict:
    valid = make_valid(n)
    return {"valid": valid,
            "error_at_end": "[" + valid[1:-1] + ",]",
            "error_at_start": "<!DOCTYPE html>" + "x" * (len(valid) - 15)}


def one_call_ms(text: str) -> float:
    start = time.perf_counter_ns()
    try:
        json.loads(text)
    except json.JSONDecodeError:
        pass
    return (time.perf_counter_ns() - start) / 1e6


def batch_ms(text: str, batch: int) -> float:
    """Time `batch` calls with one pair of clock reads and return the mean per call in ms."""
    start = time.perf_counter_ns()
    for _ in range(batch):
        try:
            json.loads(text)
        except json.JSONDecodeError:
            pass
    return (time.perf_counter_ns() - start) / 1e6 / batch


def p95(values: list[float]) -> float:
    """Nearest-rank 95th percentile of the samples."""
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return ordered[rank - 1]


def timer_step() -> dict:
    """The smallest non-zero step seen between two consecutive perf_counter_ns() reads."""
    steps: list[int] = []
    last = time.perf_counter_ns()
    while len(steps) < 500:
        now = time.perf_counter_ns()
        if now != last:
            steps.append(now - last)
            last = now
    steps.sort()
    return {"observations": len(steps), "min_ns": steps[0],
            "median_ns": int(statistics.median(steps)), "max_ns": steps[-1]}


def choose_batches() -> dict[str, int]:
    """A batch per cell whose round is about TARGET_ROUND_MS long, from a three-call pilot."""
    batches: dict[str, int] = {}
    for size_name, n in SIZES.items():
        texts = build(n)
        for condition in CONDITIONS:
            name = f"{size_name}.{condition}"
            text = texts[condition]
            pilot = statistics.median(one_call_ms(text) for _ in range(3))
            batches[name] = max(1, min(BATCH_CAP, int(round(TARGET_ROUND_MS / max(pilot, 1e-4)))))
    return batches


def run_session(batches: dict[str, int]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for size_name, n in SIZES.items():
        texts = build(n)
        for condition in CONDITIONS:
            name = f"{size_name}.{condition}"
            out[name] = [batch_ms(texts[condition], batches[name]) for _ in range(ROUNDS)]
    return out


def session_main(batches_json: str) -> None:
    batches = json.loads(batches_json)
    sys.stdout.write(json.dumps(run_session(batches)))


def main() -> None:
    batches = choose_batches()
    sessions: list[dict[str, list[float]]] = []
    for index in range(SESSIONS):
        done = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve()),
                               "--session", json.dumps(batches)],
                              capture_output=True, text=True, check=True)
        sessions.append(json.loads(done.stdout))
        print(f"session {index + 1}/{SESSIONS}: {sum(len(v) for v in sessions[-1].values())} "
              "rounds")
    step = timer_step()
    cells = {}
    for size_name, n in SIZES.items():
        texts = build(n)
        for condition in CONDITIONS:
            name = f"{size_name}.{condition}"
            text = texts[condition]
            per_session = [session[name] for session in sessions]
            rounds = [value for values in per_session for value in values]
            session_medians = [statistics.median(values) for values in per_session]
            cell = {
                "size": size_name, "condition": condition, "chars": len(text),
                "batch_calls": batches[name], "rounds_each": ROUNDS,
                "samples": len(rounds),
                "rounds_ms": [round(value, 4) for value in rounds],
                "sessions": [
                    {"median_ms": round(statistics.median(values), 4),
                     "min_ms": round(min(values), 4), "max_ms": round(max(values), 4),
                     "p95_ms": round(p95(values), 4)}
                    for values in per_session],
                "median_ms": round(statistics.median(rounds), 4),
                "min_ms": round(min(rounds), 4), "max_ms": round(max(rounds), 4),
                "p95_ms": round(p95(rounds), 4),
                "session_medians_ms": [round(value, 4) for value in sorted(session_medians)],
                "session_low_ms": round(min(session_medians), 4),
                "session_mid_ms": round(statistics.median(session_medians), 4),
                "session_high_ms": round(max(session_medians), 4),
                "session_spread_ms": round(max(session_medians) - min(session_medians), 4),
            }
            cells[name] = cell
            print(f"{name:26} {cell['chars']:>9,} chars  batch {cell['batch_calls']:>5}  "
                  f"median {cell['median_ms']:9.4f} ms  p95 {cell['p95_ms']:9.4f}  "
                  f"[{cell['min_ms']:.4f}, {cell['max_ms']:.4f}]  "
                  f"sessions {cell['session_medians_ms']}")
    payload = {"meta": {"cells": len(cells), "sizes": SIZES, "conditions": list(CONDITIONS),
                        "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "rounds_total": SESSIONS * ROUNDS * len(cells),
                        "samples_each": SESSIONS * ROUNDS,
                        "target_round_ms": TARGET_ROUND_MS, "batch_cap": BATCH_CAP,
                        "batches": batches, "batches_min": min(batches.values()),
                        "batches_max": max(batches.values()),
                        "timer_step_ns": step["min_ns"],
                        "timer_step_median_ns": step["median_ns"],
                        "timer_observations": step["observations"]},
               "cells": cells}
    out = common.save("08_timing.json", payload)
    print(f"wrote {out}: {len(cells)} cells x {SESSIONS} sessions x {ROUNDS} rounds "
          f"({len(cells) * SESSIONS * ROUNDS} rounds), clock step {step['min_ns']} ns")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--session":
        session_main(sys.argv[2])
    else:
        main()
