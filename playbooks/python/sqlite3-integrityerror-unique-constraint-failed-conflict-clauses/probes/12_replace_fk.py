#!/usr/bin/env python3
"""INSERT OR REPLACE against foreign-key children and rowid identity: ten cases x 5 fresh interpreters."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "12_replace_fk.json"
DRIVER = ROOT / "sandbox" / "replace_driver.py"
CASES = ["fk_cascade", "fk_set_null", "fk_restrict", "fk_no_action", "fk_cascade_off",
         "fk_cascade_upsert", "pk_conflict_replace", "unique_conflict_replace",
         "replace_autoincrement", "replace_without_rowid"]
RUNS = 5


def main() -> None:
    rows = {}
    for case in CASES:
        outcomes = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True,
                                  text=True, timeout=60,
                                  env={"PATH": "/usr/bin:/bin",
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            if done.returncode != 0:
                raise SystemExit(f"{case}: {done.stderr[-300:]}")
            outcomes.append(json.loads(done.stdout.strip().splitlines()[-1]))
        keys = [json.dumps(row, sort_keys=True) for row in outcomes]
        rows[case] = {"result": outcomes[0]["result"],
                      "identical_runs": keys.count(keys[0])}
        if "recursive_triggers" in outcomes[0]:
            rows[case]["recursive_triggers"] = outcomes[0]["recursive_triggers"]
    summary = {"cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
               "identical": sum(1 for case in CASES if rows[case]["identical_runs"] == RUNS)}
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cases": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(f"{case:26} {rows[case]['result'][:90]!r} identical {rows[case]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
