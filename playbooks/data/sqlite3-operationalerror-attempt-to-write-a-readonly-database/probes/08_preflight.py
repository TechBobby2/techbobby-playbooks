"""What the preflight check costs next to opening the database: microseconds per call.

    python3 probes/08_preflight.py      # writes results/08_preflight.json
"""
from __future__ import annotations

import pathlib
import shutil
import sqlite3
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRATCH = ROOT / "scratch" / "preflight"
RESULTS = ROOT / "results"
for folder in (HERE, ROOT / "sandbox"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
from common import save  # noqa: E402
import sqlguard  # noqa: E402

SESSIONS = 3
ROUNDS = 15
BATCH = 200


def make_fixture() -> pathlib.Path:
    shutil.rmtree(SCRATCH, ignore_errors=True)
    SCRATCH.mkdir(parents=True)
    path = SCRATCH / "app.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.execute("INSERT INTO t(v) VALUES('r0')")
    con.commit()
    con.close()
    return path


def one_round(call) -> float:
    started = time.perf_counter_ns()
    for _ in range(BATCH):
        call()
    return (time.perf_counter_ns() - started) / BATCH / 1000.0      # microseconds per call


def main() -> None:
    path = make_fixture()
    text = str(path)
    calls = {
        "inspect_path": lambda: sqlguard.inspect_path(text),
        "preflight": lambda: sqlguard.preflight(text),
        "connect_close": lambda: sqlite3.connect(text).close(),
    }
    cells = {}
    for key, call in calls.items():
        session_medians = []
        samples = []
        for _ in range(SESSIONS):
            rounds = [one_round(call) for _ in range(ROUNDS)]
            samples.extend(rounds)
            session_medians.append(statistics.median(rounds))
        cells[key] = {"samples_us": samples, "sessions": SESSIONS, "rounds_each": ROUNDS,
                      "batch": BATCH, "samples_each": len(samples),
                      "median_us": statistics.median(samples),
                      "min_us": min(samples), "max_us": max(samples),
                      "session_low_us": min(session_medians),
                      "session_high_us": max(session_medians)}
        print(f"{key:16} median {cells[key]['median_us']:7.2f} us  "
              f"range {cells[key]['min_us']:.2f}-{cells[key]['max_us']:.2f} us  "
              f"sessions {cells[key]['session_low_us']:.2f}-{cells[key]['session_high_us']:.2f}")
    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "batch": BATCH, "samples_each": SESSIONS * ROUNDS},
               "cells": cells}
    save("08_preflight.json", payload)
    shutil.rmtree(SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    main()
