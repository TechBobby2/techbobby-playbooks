#!/usr/bin/env python3
"""repr(), str() and hash() of the naive/aware pair, each in five fresh child interpreters."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_repr_hash.json"
DRIVER = ROOT / "sandbox" / "repr_hash_driver.py"
RUNS = 5


def run_once() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(DRIVER)], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    summary = {
        "runs": RUNS,
        "identical_all": 1 if first["identical_runs"] == RUNS else 0,
        "hash_equal_count": sum(1 for row in runs if row["hash_equal"]),
        "hash_aware_kst_equal_count": sum(1 for row in runs if row["hash_aware_kst_equal"]),
        "naive_repr_has_tzinfo_count": sum(1 for row in runs if row["naive_repr_has_tzinfo"]),
        "aware_repr_has_offset_text_count": sum(1 for row in runs
                                                if row["aware_repr_has_offset_text"]),
    }
    record = {"meta": {"runs": RUNS, "python": platform.python_version()},
              "row": first, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(json.dumps(first, ensure_ascii=False, indent=1))
    if (first["identical_runs"] != RUNS or summary["hash_equal_count"]
            or not summary["hash_aware_kst_equal_count"]
            or summary["naive_repr_has_tzinfo_count"]
            or summary["aware_repr_has_offset_text_count"]):
        raise SystemExit("repr/hash facts did not repeat as expected")


if __name__ == "__main__":
    main()
