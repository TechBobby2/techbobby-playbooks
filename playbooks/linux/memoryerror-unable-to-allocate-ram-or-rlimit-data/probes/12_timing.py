"""What an allocation costs: lazy mappings, touched pages, and the failed request itself.

    python3 probes/12_timing.py    # writes results/12_timing.json (about a minute)
"""
from __future__ import annotations

import statistics
import time

from common import MIB, save

SESSIONS = 5
RUNS_EACH = 5
ROUNDS = 1
SIZE = 256 * MIB


def work_np_zeros() -> None:
    import numpy as np
    arr = np.zeros(SIZE // 8, dtype=np.float64)
    del arr


def work_np_ones() -> None:
    import numpy as np
    arr = np.ones(SIZE // 8, dtype=np.float64)
    del arr


def work_np_zeros_fill() -> None:
    import numpy as np
    arr = np.zeros(SIZE // 8, dtype=np.float64)
    arr.fill(1.0)
    del arr


def work_np_zeros_74gib_fail() -> None:
    import numpy as np
    try:
        np.zeros((100000, 100000), dtype=np.float64)
    except MemoryError:                                                # noqa: B014 - expected
        pass


def work_bytearray_256m() -> None:
    buf = bytearray(SIZE)
    del buf


def work_mmap_private_256m() -> None:
    import mmap
    mm = mmap.mmap(-1, SIZE, flags=mmap.MAP_PRIVATE,
                   prot=mmap.PROT_READ | mmap.PROT_WRITE)
    del mm


CELLS = [
    ("np_zeros_256mib", work_np_zeros),
    ("np_ones_256mib", work_np_ones),
    ("np_zeros_256mib_fill", work_np_zeros_fill),
    ("np_zeros_74gib_fail", work_np_zeros_74gib_fail),
    ("bytearray_256mib", work_bytearray_256m),
    ("mmap_private_256mib", work_mmap_private_256m),
]


def main() -> None:
    # import once so every cell is timed after the import cost
    import numpy
    assert numpy is not None
    cells = {}
    for name, fn in CELLS:
        sessions = []
        all_values = []
        for session_index in range(SESSIONS):
            fn()                                                       # warm-up
            values = []
            for _ in range(RUNS_EACH):
                start = time.perf_counter_ns()
                fn()
                values.append((time.perf_counter_ns() - start) / 1000.0)
            sessions.append(statistics.median(values))
            all_values.extend(values)
        median_us = statistics.median(all_values)
        cells[name] = {
            "label": name, "sessions": SESSIONS, "runs_each": RUNS_EACH,
            "outcome": "ok",
            "median_us": round(median_us, 1),
            "min_us": round(min(all_values), 1), "max_us": round(max(all_values), 1),
            "session_low_us": round(min(sessions), 1),
            "session_high_us": round(max(sessions), 1),
            "runs": len(all_values),
            "median_ms": round(median_us / 1000.0, 3),
            "min_ms": round(min(all_values) / 1000.0, 3),
            "max_ms": round(max(all_values) / 1000.0, 3),
        }
        row = cells[name]
        print(f"{name:<24} median {row['median_ms']:>9} ms  "
              f"({row['min_ms']} to {row['max_ms']})  "
              f"sessions {row['session_low_us']}..{row['session_high_us']} us")
    payload = {"meta": {"cells": len(CELLS), "sessions": SESSIONS,
                        "runs_each": RUNS_EACH, "rounds_each": ROUNDS,
                        "runs_total": len(CELLS) * SESSIONS * RUNS_EACH,
                        "size_mib": SIZE // MIB},
               "cells": cells}
    save("12_timing.json", payload)
    print("timing values:", payload["meta"]["runs_total"])


if __name__ == "__main__":
    main()
