"""Replay the five Quick fix commands and record what each printed.

The commands are the five-line Quick fix block in the article and are replayed with
bash from sandbox/.

    python3 probes/11_quickfix.py    # writes results/11_quickfix.json
"""
from __future__ import annotations

import json
import subprocess

from common import save

HERE = __import__("pathlib").Path(__file__).resolve().parent
ROOT = HERE.parent

SHELL_QUICKFIX = (
    "python3 -c \"import concurrent.futures as cf; print(type(cf.ThreadPoolExecutor()).__name__)\"\n"
    "python3 -c \"import concurrent.futures as cf; ex=cf.ThreadPoolExecutor(); "
    "ex.submit(lambda: 1).result(); ex.shutdown(); ex.submit(lambda: 2)\" 2>&1 | tail -1\n"
    "python3 -c \"import atexit, concurrent.futures as cf; ex=cf.ThreadPoolExecutor(); "
    "atexit.register(lambda: ex.submit(lambda: 1))\" 2>&1 | tail -1\n"
    "python3 -c \"import asyncio; loop=asyncio.new_event_loop(); "
    "loop.run_until_complete(loop.shutdown_default_executor()); "
    "loop.run_in_executor(None, lambda: 1)\" 2>&1 | tail -1\n"
    "python3 executorshield.py")

RUNS = 5
EXPECT = [
    "ThreadPoolExecutor",
    "RuntimeError: cannot schedule new futures after shutdown",
    "RuntimeError: cannot schedule new futures after interpreter shutdown",
    "RuntimeError: Executor shutdown has been called",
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
    for needle in ("executor state: class=ThreadPoolExecutor shutdown=False",
                   "after-interpreter-shutdown", "SubmitGate.submit() returns None"):
        if needle not in last:
            raise SystemExit(f"command 5 output lacks {needle!r}: {last!r}")
    payload = {"meta": {"commands": len(rows), "runs_each": RUNS}, "commands": rows}
    save("11_quickfix.json", payload)
    print("saved 11_quickfix.json")


if __name__ == "__main__":
    main()
