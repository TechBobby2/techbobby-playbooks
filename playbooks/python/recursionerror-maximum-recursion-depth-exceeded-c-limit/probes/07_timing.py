"""What it costs to reach each limit: 4 cells x 5 sessions x 9 rounds = 45 samples per cell.

    python3 probes/07_timing.py    # writes results/07_timing.json
"""
from __future__ import annotations

import statistics

from common import last_json, run_py, save

SESSIONS = 5
ROUNDS = 9

HIT_CODE = """import json, sys, time
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
ROUNDS = {rounds}
def probe(n=0):
    try:
        return probe(n + 1)
    except RecursionError:
        return n
samples = []
depths = []
for _ in range(ROUNDS):
    start = time.perf_counter()
    depth = probe()
    samples.append((time.perf_counter() - start) * 1000.0)
    depths.append(depth)
print(json.dumps({{"samples_ms": samples, "depths": depths}}))
"""

REPR_CODE = """import json, time
ROUNDS = {rounds}
a = []
for _ in range(5000):
    a = [a]
samples = []
length = 0
for _ in range(ROUNDS):
    start = time.perf_counter()
    length = len(repr(a))
    samples.append((time.perf_counter() - start) * 1000.0)
print(json.dumps({{"samples_ms": samples, "length": length}}))
"""

JSON_CODE = """import json, time
ROUNDS = {rounds}
s = "[" * 5000 + "]" * 5000
samples = []
length = 0
for _ in range(ROUNDS):
    start = time.perf_counter()
    length = len(json.dumps(json.loads(s)))
    samples.append((time.perf_counter() - start) * 1000.0)
print(json.dumps({{"samples_ms": samples, "length": length}}))
"""


def p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    rank = __import__("math").ceil(0.95 * len(ordered))
    return ordered[rank - 1]


def session(code: str) -> dict:
    result = run_py(code)
    data = last_json(result["stdout"]) or {}
    data["returncode"] = result["returncode"]
    return data


def main() -> None:
    specs = {
        "hit_1000": HIT_CODE.format(limit=0, rounds=ROUNDS),
        "hit_10000": HIT_CODE.format(limit=10000, rounds=ROUNDS),
        "repr_5000": REPR_CODE.format(rounds=ROUNDS),
        "json_decode_5000": JSON_CODE.format(rounds=ROUNDS),
    }
    cells = {}
    for key, code in specs.items():
        samples: list[float] = []
        session_medians: list[float] = []
        depths: set[int] = set()
        lengths: set[int] = set()
        rcs: set[int] = set()
        for _ in range(SESSIONS):
            data = session(code)
            rcs.add(data.get("returncode"))
            values = data.get("samples_ms", [])
            samples.extend(values)
            session_medians.append(statistics.median(values))
            depths.update(data.get("depths", []))
            if "length" in data:
                lengths.add(data["length"])
        cells[key] = {
            "samples_ms": samples,
            "median_ms": statistics.median(samples),
            "p95_ms": p95(samples),
            "min_ms": min(samples),
            "max_ms": max(samples),
            "session_medians_ms": session_medians,
            "session_low_ms": min(session_medians),
            "session_high_ms": max(session_medians),
            "sessions": SESSIONS, "rounds_each": ROUNDS, "samples": len(samples),
            "returncodes": sorted(rcs), "depths": sorted(depths), "lengths": sorted(lengths),
        }
        print(f"{key:18} median={cells[key]['median_ms']:8.3f} ms "
              f"p95={cells[key]['p95_ms']:8.3f} range={cells[key]['min_ms']:.3f}-"
              f"{cells[key]['max_ms']:.3f} sessions={cells[key]['session_low_ms']:.3f}-"
              f"{cells[key]['session_high_ms']:.3f} depths={cells[key]['depths']}")

    per_frame_us = ((cells["hit_10000"]["median_ms"] - cells["hit_1000"]["median_ms"])
                    / (9998 - 998) * 1000.0)
    derived = {"per_python_frame_us": round(per_frame_us, 4),
               "frames_between": 9000}
    print("derived:", derived)

    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "samples_each": SESSIONS * ROUNDS,
                        "samples_total": len(cells) * SESSIONS * ROUNDS},
               "cells": cells, "derived": derived}
    save("07_timing.json", payload)
    print("saved 07_timing.json")


if __name__ == "__main__":
    main()
