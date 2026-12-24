"""A C-limit RecursionError can arrive with no message suffix at all.

A self-comparing __lt__ and a __getattr__ loop stop at a fixed depth whether the
Python limit is the default 1,000 or is raised to 20,000 or 1,000,000. The failure
depth does not follow the limit, and recurguard.classify() tells the suffix-less C
stop (c-call-no-suffix) from the Python frame limit (python-frames) by comparing it
with sys.getrecursionlimit() - 10.

    python3 probes/18_no_suffix.py    # writes results/18_no_suffix.json
"""
from __future__ import annotations

import json
import pathlib

from common import last_json, run_py, save

HERE = pathlib.Path(__file__).resolve().parent
SANDBOX = str(HERE.parent / "sandbox")

CODE = """import json, sys
sys.path.insert(0, {sandbox!r})
import recurguard
sys.setrecursionlimit({limit})
try:
{body}
except RecursionError as exc:
    out = {{"type": type(exc).__name__, "message": str(exc),
           "failure_depth": recurguard.failure_depth(exc),
           "limit": sys.getrecursionlimit(),
           "cause": recurguard.classify(exc)}}
print(json.dumps(out))
"""

LT_BODY = ("    class A:\n"
           "        def __lt__(self, other):\n"
           "            return self < other\n"
           "    RESULT = A() < A()")
GETATTR_BODY = ("    class B:\n"
                "        def __getattr__(self, name):\n"
                "            return getattr(self, name)\n"
                "    RESULT = B().x")

CELLS = [
    ("lt_default_1000", "lt", 1000, "self-comparing __lt__, default limit 1,000"),
    ("lt_limit_20000", "lt", 20000, "self-comparing __lt__, limit 20,000"),
    ("lt_limit_1000000", "lt", 1000000, "self-comparing __lt__, limit 1,000,000"),
    ("getattr_default_1000", "getattr", 1000, "__getattr__ loop, default limit 1,000"),
    ("getattr_limit_20000", "getattr", 20000, "__getattr__ loop, limit 20,000"),
    ("getattr_limit_1000000", "getattr", 1000000, "__getattr__ loop, limit 1,000,000"),
]


def run_cell(kind: str, limit: int) -> dict:
    body = LT_BODY if kind == "lt" else GETATTR_BODY
    result = run_py(CODE.format(sandbox=SANDBOX, limit=limit, body=body))
    data = last_json(result["stdout"]) or {}
    return {
        "type": data.get("type"),
        "message": data.get("message"),
        "failure_depth": data.get("failure_depth"),
        "limit": data.get("limit"),
        "cause": data.get("cause"),
        "returncode": result["returncode"],
        "signal": result["signal"],
    }


def main() -> None:
    cells = {}
    for key, kind, limit, label in CELLS:
        runs = [run_cell(kind, limit) for _ in range(5)]
        base = json.dumps(runs[0], sort_keys=True, ensure_ascii=False)
        record = dict(runs[0])
        record.update({
            "label": label, "kind": kind, "limit_set": limit,
            "identical_runs": sum(1 for run in runs
                                  if json.dumps(run, sort_keys=True, ensure_ascii=False) == base),
            "runs": 5,
        })
        cells[key] = record
        print(f"{key:24} cause={record['cause']:<16} msg={record['message']!r} "
              f"failure_depth={record['failure_depth']} limit={record['limit']} "
              f"identical={record['identical_runs']}/5")

    lt_depths = {cells["lt_limit_20000"]["failure_depth"],
                 cells["lt_limit_1000000"]["failure_depth"]}
    getattr_depths = {cells["getattr_limit_20000"]["failure_depth"],
                      cells["getattr_limit_1000000"]["failure_depth"]}
    payload = {
        "meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
        "derived": {
            "lt_c_depth_at_both_limits": len(lt_depths) == 1,
            "getattr_c_depth_at_both_limits": len(getattr_depths) == 1,
            "lt_failure_depth": cells["lt_limit_1000000"]["failure_depth"],
            "getattr_failure_depth": cells["getattr_limit_1000000"]["failure_depth"],
        },
        "cells": cells,
    }
    save("18_no_suffix.json", payload)
    print("saved 18_no_suffix.json")


if __name__ == "__main__":
    main()
