"""What an uncaught RecursionError prints: the traceback is compressed to a repeated-line count.

    python3 probes/06_traceback.py    # writes results/06_traceback.json
"""
from __future__ import annotations

import json

from common import run_py, save

UNCAUGHT = """import sys
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
def probe():
    return probe()
probe()
"""

CAUGHT = """import json, sys, traceback
LIMIT = {limit}
if LIMIT:
    sys.setrecursionlimit(LIMIT)
def probe():
    return probe()
try:
    probe()
except RecursionError as exc:
    tb = traceback.extract_tb(exc.__traceback__)
    text = "".join(traceback.format_exception(exc))
    lines = text.splitlines()
    repeated = [line.strip() for line in lines if "Previous line repeated" in line]
    print(json.dumps({{"frames": len(tb), "formatted_lines": len(lines),
                      "repeated_line": repeated[0] if repeated else "",
                      "last_line": lines[-1] if lines else ""}}))
"""


def parse_uncaught(result: dict) -> dict:
    lines = result["stderr"].splitlines()
    repeated = [line.strip() for line in lines if "Previous line repeated" in line]
    return {
        "returncode": result["returncode"],
        "stderr_lines": len(lines),
        "repeated_line": repeated[0] if repeated else "",
        "last_line": lines[-1] if lines else "",
        "first_line": lines[0] if lines else "",
        "has_previous_frames": "File \"<string>\"" in result["stderr"],
    }


def main() -> None:
    cells = {}
    for limit in (100, 1000, 5000, 100000):
        key = f"uncaught_{limit}"
        runs = [parse_uncaught(run_py(UNCAUGHT.format(limit=limit))) for _ in range(5)]
        base = json.dumps(runs[0], sort_keys=True)
        cells[key] = dict(runs[0])
        cells[key].update({"limit": limit, "runs": 5,
                           "identical_runs": sum(1 for r in runs
                                                 if json.dumps(r, sort_keys=True) == base)})
        print(f"{key:18} rc={runs[0]['returncode']} lines={runs[0]['stderr_lines']} "
              f"{runs[0]['repeated_line']} | {runs[0]['last_line']} "
              f"({cells[key]['identical_runs']}/5)")

    caught = {}
    for limit in (1000, 5000):
        key = f"caught_{limit}"
        runs = []
        for _ in range(5):
            result = run_py(CAUGHT.format(limit=limit))
            data = json.loads(result["stdout"].strip().splitlines()[-1])
            data["returncode"] = result["returncode"]
            runs.append(data)
        base = json.dumps(runs[0], sort_keys=True)
        caught[key] = dict(runs[0])
        caught[key].update({"limit": limit, "runs": 5,
                            "identical_runs": sum(1 for r in runs
                                                  if json.dumps(r, sort_keys=True) == base)})
        print(f"{key:18} frames={runs[0]['frames']} formatted_lines={runs[0]['formatted_lines']} "
              f"{runs[0]['repeated_line']} ({caught[key]['identical_runs']}/5)")

    payload = {"meta": {"uncaught_cells": len(cells), "caught_cells": len(caught),
                        "runs_each": 5},
               "uncaught": cells, "caught": caught}
    save("06_traceback.json", payload)
    print("saved 06_traceback.json")


if __name__ == "__main__":
    main()
