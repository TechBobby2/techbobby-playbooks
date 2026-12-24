"""Replay the five Quick fix commands and record what each printed.

The commands are the five-line Quick fix block in the article and are replayed with
bash from sandbox/.

    python3 probes/12_quickfix.py    # writes results/12_quickfix.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess

from common import save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

SHELL_QUICKFIX = (
    "python3 -c \"import sys; print('python limit', sys.getrecursionlimit())\"\n"
    "ulimit -s\n"
    "python3 -c \"import threading; print('thread stack', threading.stack_size())\"\n"
    "python3 -c \"import resource; print(resource.getrlimit(resource.RLIMIT_STACK)[0])\"\n"
    "python3 recurguard.py")

RUNS = 5
EXPECT = [
    "python limit 1000",
    "8192",
    "thread stack 0",
    "8388608",
]


def run_command(line: str) -> dict:
    proc = subprocess.run(["bash", "-c", line], cwd=ROOT / "sandbox",
                          capture_output=True, text=True, timeout=60)
    first = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    return {"stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(),
            "status": proc.returncode, "output_first_line": first}


def main() -> None:
    lines = SHELL_QUICKFIX.strip().splitlines()
    if len(lines) != 5:
        raise SystemExit(f"the quick fix has {len(lines)} lines, expected 5")
    rows = []
    for index, line in enumerate(lines, start=1):
        runs = [run_command(line) for _ in range(RUNS)]
        base = json.dumps(runs[0], sort_keys=True)
        identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == base)
        row = {"index": index, "command": line, "stdout": runs[0]["stdout"],
               "stderr": runs[0]["stderr"], "status": runs[0]["status"],
               "output_first_line": runs[0]["output_first_line"],
               "identical_runs": identical, "runs": RUNS}
        rows.append(row)
        print(f"c{index} rc={row['status']} ident={identical}/5 :: {row['output_first_line'][:100]}")
        if row["status"] != 0:
            raise SystemExit(f"quick fix command {index} failed: {row['stderr']}")
        if index <= len(EXPECT) and row["output_first_line"] != EXPECT[index - 1]:
            raise SystemExit(f"command {index} printed {row['output_first_line']!r}, "
                             f"expected {EXPECT[index - 1]!r}")
    last = rows[-1]["stdout"]
    for needle in ("python limit 1000", "plain-repr depth estimate", "C limit 10000",
                   "cause: python-frames"):
        if needle not in last:
            raise SystemExit(f"command 5 output lacks {needle!r}: {last!r}")
    payload = {"meta": {"commands": len(rows), "runs_each": RUNS},
               "commands": rows}
    save("12_quickfix.json", payload)
    print("saved 12_quickfix.json")


if __name__ == "__main__":
    main()
