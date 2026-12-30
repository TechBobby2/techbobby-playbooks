#!/usr/bin/env python3
"""Experiment C: what a full walk costs at 1,000 / 100,000 / 1,000,000 keys, five reps each."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_cost.json"
DRIVER = ROOT / "sandbox" / "cost_driver.py"
SIZES = [1000, 100000, 1000000]
METHODS = ["items_loop", "list_keys_lookup", "list_items", "copy_items", "lock_items",
           "lock_copy_iter"]
REPS = 5


def run_once(n: int) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), str(n)], capture_output=True,
                          text=True, timeout=300, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"n={n}: exit {done.returncode}: {done.stderr[-400:]}")
    return json.loads(done.stdout)


def main() -> None:
    rows: dict[str, dict] = {}
    for n in SIZES:
        record = run_once(n)
        rows[str(n)] = record["methods"]
    for n in SIZES:
        want = n * (n - 1) // 2
        for method in METHODS:
            cell = rows[str(n)][method]
            cell["identical_totals"] = len(cell["totals"]) == 1
            cell["total"] = want
            assert cell["totals"] == [want], (method, cell["totals"])
    summary = {
        "sizes": len(SIZES), "methods": len(METHODS), "reps": REPS,
        "total_runs": len(SIZES) * len(METHODS) * REPS,
        "n_1000_median": {m: rows["1000"][m]["median_ms"] for m in METHODS},
        "n_100000_median": {m: rows["100000"][m]["median_ms"] for m in METHODS},
        "n_1000000_median": {m: rows["1000000"][m]["median_ms"] for m in METHODS},
    }
    out = {"meta": {"python": platform.python_version(), "reps": REPS, "sizes": SIZES,
                    "methods": METHODS},
           "order": [str(n) for n in SIZES], "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for n in SIZES:
        for method in METHODS:
            cell = rows[str(n)][method]
            print(f"n={n:8} {method:17} median {cell['median_ms']:9.3f} ms "
                  f"({cell['min_ms']:.3f}-{cell['max_ms']:.3f})")


if __name__ == "__main__":
    main()
