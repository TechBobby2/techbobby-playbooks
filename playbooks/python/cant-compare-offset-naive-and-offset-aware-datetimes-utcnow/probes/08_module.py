#!/usr/bin/env python3
"""Exercise tzguard.py: the command line rows and the function checks."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "07_module.json"
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))

import tzguard  # noqa: E402

ROWS = [
    ("both_aware", ["--a", "2026-12-30T12:00:00+00:00", "--b", "2026-12-30T12:00:00+09:00"], 0),
    ("mixed_z", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00Z"], 2),
    ("mixed_offset", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00+00:00"], 2),
    ("assume_naive", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                      "--assume-hours", "9"], 0),
    ("assume_mixed", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00Z",
                      "--assume-hours", "9"], 0),
    ("json_pair", ["--a", "2026-12-30T12:00:00Z", "--b", "2026-12-30T12:00:00Z", "--json"], 0),
    ("single_aware", ["--a", "2026-12-30T12:00:00Z"], 0),
    ("single_naive", ["--a", "2026-12-30T12:00:00"], 3),
    ("both_naive", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T13:00:00"], 3),
    ("bad_input", ["--a", "not-a-date"], 1),
    ("assume_half_hour", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T07:00:00Z",
                          "--assume-hours", "5.5"], 0),
    ("assume_out_of_range", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                             "--assume-hours", "30"], 1),
    ("assume_not_number", ["--a", "2026-12-30T12:00:00", "--b", "2026-12-30T12:00:00",
                           "--assume-hours", "nine"], 1),
    ("no_arguments", [], 1),
]


def run_cli(name: str, args: list[str], expected: int) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(SANDBOX / "tzguard.py"), *args],
                          capture_output=True, text=True, timeout=60, env=env)
    stdout = done.stdout.strip()
    stderr = done.stderr.strip()
    return {"args": args, "returncode": done.returncode, "expected": expected,
            "ok": done.returncode == expected,
            "stdout_first": stdout.splitlines()[0] if stdout else "",
            "stderr_head": stderr.splitlines()[-1] if stderr else ""}


def main() -> None:
    cli = {}
    for name, args, expected in ROWS:
        cli[name] = run_cli(name, args, expected)

    checks = {}
    utc = timezone.utc
    kst = timezone(timedelta(hours=9))
    naive = datetime(2026, 12, 30, 12, 0, 0)
    aware = datetime(2026, 12, 30, 12, 0, 0, tzinfo=utc)
    aware_kst = datetime(2026, 12, 30, 21, 0, 0, tzinfo=kst)

    def expect(key: str, got, wanted) -> None:
        checks[key] = {"got": got, "wanted": wanted, "ok": got == wanted}

    expect("awareness_naive", tzguard.awareness(naive), "naive")
    expect("awareness_aware", tzguard.awareness(aware), "aware")
    try:
        tzguard.require_aware(naive)
        raised = ""
    except ValueError as exc:
        raised = str(exc)
    expect("require_aware_raises", raised,
           "value is naive: attach a timezone before comparing or subtracting")
    expect("require_aware_passes", tzguard.require_aware(aware) is aware, True)
    try:
        tzguard.to_utc(naive)
        raised = ""
    except ValueError as exc:
        raised = str(exc)
    expect("to_utc_naive_raises", raised,
           "naive datetime with no assume=: refusing to guess a timezone")
    expect("to_utc_assume", tzguard.to_utc(naive, kst).isoformat(), "2026-12-30T03:00:00+00:00")
    expect("to_utc_aware", tzguard.to_utc(aware_kst).isoformat(), "2026-12-30T12:00:00+00:00")
    expect("timestamp_same_instant",
           tzguard.timestamp_utc(aware_kst) - tzguard.timestamp_utc(aware), 0.0)
    epoch = int(datetime(2026, 12, 30, 12, 0, 0, tzinfo=utc).timestamp())
    expect("timestamp_utc_value", tzguard.timestamp_utc(aware), float(epoch))
    expect("compare_equal", tzguard.compare(aware, aware_kst), 0)
    expect("compare_naive_assumed", tzguard.compare(naive, aware, utc), 0)
    expect("parse_utc_z", tzguard.parse_utc("2026-12-30T12:00:00Z").isoformat(),
           "2026-12-30T12:00:00+00:00")
    try:
        tzguard.parse_utc("2026-12-30T12:00:00")
        raised = ""
    except ValueError as exc:
        raised = str(exc)
    expect("parse_utc_naive_raises", raised,
           "text is naive: attach a timezone before comparing or subtracting")
    expect("diagnose_mixed", tzguard.diagnose(naive, aware)["verdict"], "mixed")
    expect("diagnose_both", tzguard.diagnose(aware, aware_kst)["verdict"], "both-aware")
    expect("diagnose_naive", tzguard.diagnose(naive, naive)["verdict"], "both-naive")
    expect("describe_naive", tzguard.describe(naive)["tzinfo"], "None")
    expect("describe_naive_offset", tzguard.describe(naive)["offset_seconds"], None)
    expect("describe_kst", tzguard.describe(aware_kst)["offset_seconds"], 32400)
    expect("parse_utc_fraction",
           tzguard.parse_utc("2026-12-30T12:00:00.123456789Z").isoformat(),
           "2026-12-30T12:00:00.123456+00:00")
    expect("parse_utc_offset_seconds",
           tzguard.parse_utc("2026-12-30T12:00:00+09:00:30").isoformat(),
           "2026-12-30T02:59:30+00:00")

    summary = {
        "cli_rows": len(cli),
        "cli_ok": sum(1 for row in cli.values() if row["ok"]),
        "checks": len(checks),
        "checks_ok": sum(1 for row in checks.values() if row["ok"]),
        "exit_mixed": cli["mixed_z"]["returncode"],
        "exit_naive": cli["single_naive"]["returncode"],
        "exit_both_naive": cli["both_naive"]["returncode"],
        "exit_usage": cli["no_arguments"]["returncode"],
        "epoch_value": epoch,
    }
    record = {"meta": {"python": platform.python_version()},
              "cli_order": [name for name, _a, _e in ROWS], "cli": cli,
              "checks": checks, "summary": summary,
              "constants": {"exit_ok": tzguard.EXIT_OK, "exit_mixed": tzguard.EXIT_MIXED,
                            "exit_naive": tzguard.EXIT_NAIVE, "exit_input": tzguard.EXIT_INPUT}}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name, row in cli.items():
        print(f"  {name:14} rc={row['returncode']} (want {row['expected']}) "
              f"{row['stdout_first'][:70]!r}")
    failed = [k for k, v in checks.items() if not v["ok"]]
    print("failed checks:", failed)
    if failed or summary["cli_ok"] != summary["cli_rows"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
