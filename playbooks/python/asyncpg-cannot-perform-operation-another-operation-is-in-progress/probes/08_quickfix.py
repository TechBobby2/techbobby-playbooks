"""Replay the five Quick fix shell commands and record what each printed.

    python3 probes/08_quickfix.py    # writes results/08_quickfix.json
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import pgprobe  # noqa: E402
import postkit  # noqa: E402
from common import save  # noqa: E402

RUNS = 5
EXPECT_PREFIX = [
    "0.32.0",
    "InterfaceError: cannot perform operation: another operation is in progress",
    "str: second",
    "another-operation: cannot perform operation: another operation is in progress",
    '{"kind": "closed"',
]


def run_command(line: str, dsn: str) -> dict:
    env = dict(os.environ, DATABASE_URL=dsn)
    proc = subprocess.run(["bash", "-c", line], cwd=ROOT / "sandbox",
                          capture_output=True, text=True, timeout=60, env=env)
    first = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    return {"stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(),
            "status": proc.returncode, "output_first_line": first}


def main() -> None:
    lines = postkit.SHELL_QUICKFIX.strip().splitlines()
    if len(lines) != 5:
        raise SystemExit(f"the quick fix has {len(lines)} lines, expected 5")
    rows = []
    with pgprobe.Cluster("quickfix") as cluster:
        dsn = cluster.uri()
        for index, line in enumerate(lines, start=1):
            runs = [run_command(line, dsn) for _ in range(RUNS)]
            base = json.dumps(runs[0], sort_keys=True)
            identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == base)
            row = {"index": index, "command": line, "stdout": runs[0]["stdout"],
                   "stderr": runs[0]["stderr"], "status": runs[0]["status"],
                   "output_first_line": runs[0]["output_first_line"],
                   "identical_runs": identical, "runs": RUNS}
            rows.append(row)
            print(f"c{index} rc={row['status']} ident={identical}/5 :: "
                  f"{row['output_first_line'][:110]}")
            if row["status"] != 0:
                raise SystemExit(f"quick fix command {index} failed: {row['stderr']}")
            if not row["output_first_line"].startswith(EXPECT_PREFIX[index - 1]):
                raise SystemExit(f"command {index} printed {row['output_first_line']!r}, "
                                 f"expected {EXPECT_PREFIX[index - 1]!r}")
    last = rows[-1]["stdout"]
    for needle in ('"kind": "closed"', '"where": "client"', '"retry_same_connection": false'):
        if needle not in last:
            raise SystemExit(f"command 5 output lacks {needle!r}: {last!r}")
    save("08_quickfix.json", {"meta": {"commands": len(rows), "runs_each": RUNS},
                              "commands": rows})
    print("saved 08_quickfix.json")


if __name__ == "__main__":
    main()
