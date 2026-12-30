#!/usr/bin/env python3
"""tzguard.py edge cases: each run five times in a fresh child interpreter and compared."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "12_edges.json"
DRIVER = ROOT / "sandbox" / "edge_driver.py"
RUNS = 5

ORDER = ["fold_raw", "fold_tzguard", "date_object", "none_tzinfo", "parse_fraction",
         "parse_offsets", "parse_rejects", "assume_string", "zoneinfo_fold_assume",
         "describe_naive"]

NAIVE_MESSAGE = "ValueError: text is naive: attach a timezone before comparing or subtracting"
REQUIRE_MESSAGE = ("ValueError: value is naive: attach a timezone before comparing or "
                   "subtracting")
DATE_MESSAGE = "TypeError: expected datetime, got date"

EXPECTED = {
    "fold_raw": {
        "subtract_s": 0.0, "eq": True, "offset0_s": -14400, "offset1_s": -18000,
        "utc0": "2026-11-01T05:30:00+00:00", "utc1": "2026-11-01T06:30:00+00:00",
    },
    "fold_tzguard": {
        "verdict": "both-aware", "delta_seconds": -3600.0, "message": "a - b = -3600 s",
        "compare": -1, "utc0": "2026-11-01T05:30:00+00:00",
        "utc1": "2026-11-01T06:30:00+00:00",
    },
    "date_object": {"is_aware": DATE_MESSAGE, "awareness": DATE_MESSAGE, "to_utc": DATE_MESSAGE},
    "none_tzinfo": {
        "is_aware": False, "awareness": "naive", "diagnose_mixed": "mixed",
        "to_utc_with_utc": "2026-12-30T12:00:00+00:00", "require_aware": REQUIRE_MESSAGE,
    },
    "parse_fraction": {
        "half": "2026-12-30T12:00:00.500000+00:00",
        "long": "2026-12-30T12:00:00.123456+00:00", "microsecond": 123456,
    },
    "parse_offsets": {
        "offset_seconds": "2026-12-30T02:59:30+00:00",
        "negative_zero": "2026-12-30T12:00:00+00:00",
        "compact": "2026-12-30T03:00:00+00:00",
    },
    "parse_rejects": {
        "lowercase_z": "ValueError: Invalid isoformat string: '2026-12-30T12:00:00z'",
        "bare_date": NAIVE_MESSAGE, "naive": NAIVE_MESSAGE,
    },
    "assume_string": {"error": "TypeError: assume must be a tzinfo, got str"},
    "zoneinfo_fold_assume": {
        "fold0": "2026-11-01T05:30:00+00:00", "fold1": "2026-11-01T06:30:00+00:00",
    },
    "describe_naive": {
        "tzinfo": "None", "offset_seconds": None,
        "keys": ["awareness", "iso", "offset_seconds", "tzinfo"],
    },
}


def run_once(case: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{case}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cases = {}
    for case in ORDER:
        runs = [run_once(case) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["ok"] = {key: first[key] for key in EXPECTED[case]} == EXPECTED[case]
        cases[case] = first
    summary = {
        "cases": len(ORDER),
        "ok": sum(1 for case in ORDER if cases[case]["ok"]),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for case in ORDER if cases[case]["identical_runs"] == RUNS),
    }
    record = {"meta": {"runs_each": RUNS, "python": platform.python_version()},
              "order": ORDER, "cases": cases, "expected": EXPECTED, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in ORDER:
        print(f"{case:22} ok={cases[case]['ok']} identical={cases[case]['identical_runs']}/{RUNS}")
        if not cases[case]["ok"]:
            print("   got     ", json.dumps(cases[case], sort_keys=True))
            print("   expected", json.dumps(EXPECTED[case], sort_keys=True))
    if summary["ok"] != len(ORDER):
        raise SystemExit("edge case results do not match the expected values")


if __name__ == "__main__":
    main()
