#!/usr/bin/env python3
"""Safe sqlite3 round trip: a custom adapter/converter pair and the integer epoch route."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import sqlite3
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "10_sqlite_safe.json"
DRIVER = ROOT / "sandbox" / "sqlite_safe_driver.py"
RUNS = 5
TZS = ["UTC", "Asia/Seoul", "America/New_York"]
ADAPTER_ORDER = ["aware_us0", "aware_us5", "aware_kst", "naive_refused"]


def run_once(case: str, tz: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = tz
    done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{case}/{tz}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def five(case: str, tz: str) -> dict:
    runs = [run_once(case, tz) for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    return first


def main() -> None:
    cases = {case: five(case, "UTC") for case in ADAPTER_ORDER}
    epoch = {tz: five("epoch", tz) for tz in TZS}
    adapter_warnings = sum(len(cases[c]["insert_warnings"]) + len(cases[c].get("read_warnings", []))
                           for c in ADAPTER_ORDER)
    epoch_rows = [epoch[tz] for tz in TZS]
    epoch_same = len({(row["epoch"], row["stored_text"], row["read_value_iso"],
                       row["read_tzinfo"]) for row in epoch_rows}) == 1
    checks = {
        "aware_us0_aware": (cases["aware_us0"].get("read_value_iso") == "2026-12-30T12:00:00+00:00"
                            and cases["aware_us0"].get("read_tzinfo") == "UTC"),
        "aware_us5_aware": (cases["aware_us5"].get("read_value_iso")
                            == "2026-12-30T12:00:00.000005+00:00"
                            and cases["aware_us5"].get("read_tzinfo") == "UTC"),
        "aware_kst_normalised": (cases["aware_kst"].get("stored_text")
                                 == "2026-12-30T12:00:00+00:00"
                                 and cases["aware_kst"].get("read_value_iso")
                                 == "2026-12-30T12:00:00+00:00"),
        "naive_refused": (cases["naive_refused"]["read_outcome"] == "ValueError"
                          and "refusing to store a naive datetime"
                          in cases["naive_refused"].get("error", "")),
        "epoch_same_in_three_tz": epoch_same,
        "no_deprecation_warnings": adapter_warnings == 0,
    }
    summary = {
        "adapter_cases": len(ADAPTER_ORDER),
        "runs_each": RUNS,
        "adapter_runs": len(ADAPTER_ORDER) * RUNS,
        "epoch_timezones": len(TZS),
        "epoch_runs": len(TZS) * RUNS,
        "total_runs": (len(ADAPTER_ORDER) + len(TZS)) * RUNS,
        "identical_all": sum(1 for c in ADAPTER_ORDER if cases[c]["identical_runs"] == RUNS)
                         + sum(1 for tz in TZS if epoch[tz]["identical_runs"] == RUNS),
        "adapter_warnings": adapter_warnings,
        "aware_us0_read": cases["aware_us0"].get("read_value_iso", ""),
        "aware_us5_read": cases["aware_us5"].get("read_value_iso", ""),
        "aware_kst_stored": cases["aware_kst"].get("stored_text", ""),
        "aware_kst_read": cases["aware_kst"].get("read_value_iso", ""),
        "naive_error": f"{cases['naive_refused']['read_outcome']}: "
                       f"{cases['naive_refused'].get('error', '')}",
        "epoch_value": epoch["UTC"]["epoch"],
        "epoch_read": epoch["UTC"]["read_value_iso"],
        "checks": checks,
        "checks_ok": sum(1 for ok in checks.values() if ok),
    }
    record = {"meta": {"runs_each": RUNS, "python": platform.python_version(),
                       "sqlite": sqlite3.sqlite_version, "timezones": TZS,
                       "total_runs": summary["total_runs"]},
              "order": ADAPTER_ORDER, "cases": cases, "epoch_order": TZS, "epoch": epoch,
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in ADAPTER_ORDER:
        row = cases[case]
        print(f"{case:14} stored={row.get('stored_text')!r} -> {row['read_outcome']} "
              f"{row.get('read_value_iso', row.get('error', ''))} "
              f"warnings={row['insert_warnings']} identical={row['identical_runs']}/{RUNS}")
    for tz in TZS:
        row = epoch[tz]
        print(f"epoch/{tz:16} {row['epoch']} -> {row['read_value_iso']} "
              f"identical={row['identical_runs']}/{RUNS}")
    if summary["checks_ok"] != len(checks):
        raise SystemExit(f"safe round trip checks failed: {checks}")


if __name__ == "__main__":
    main()
