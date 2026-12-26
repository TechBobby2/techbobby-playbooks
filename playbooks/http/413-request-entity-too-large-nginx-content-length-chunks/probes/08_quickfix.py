"""Replay the five Quick fix shell commands and record what each printed.

    python3 probes/08_quickfix.py    # writes results/08_quickfix.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

from common import save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import postkit  # noqa: E402

RUNS = 5
EXPECT_PREFIX = [
    "1048576",
    "1048576 1048576",
    "413 Request Entity Too Large Maximum request body size 1024 exceeded.",
    "layers: cloudflare=100 MiB, nginx=25 MiB, aiohttp=1 MiB -> lowest limit: aiohttp at 1 MiB",
]


def run_command(line: str) -> dict:
    proc = subprocess.run(["bash", "-c", line], cwd=ROOT / "sandbox",
                          capture_output=True, text=True, timeout=60)
    first = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    return {"stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(),
            "status": proc.returncode, "output_first_line": first}


def main() -> None:
    lines = postkit.SHELL_QUICKFIX.strip().splitlines()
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
        print(f"c{index} rc={row['status']} ident={identical}/5 :: {row['output_first_line'][:110]}")
        if row["status"] != 0:
            raise SystemExit(f"quick fix command {index} failed: {row['stderr']}")
        if index <= len(EXPECT_PREFIX) and not row["output_first_line"].startswith(
                EXPECT_PREFIX[index - 1]):
            raise SystemExit(f"command {index} printed {row['output_first_line']!r}, "
                             f"expected {EXPECT_PREFIX[index - 1]!r}")
    last = rows[-1]["stdout"]
    for needle in ('"kind": "aiohttp-body"', '"limit_bytes": 1048576', '"status": 413'):
        if needle not in last:
            raise SystemExit(f"command 5 output lacks {needle!r}: {last!r}")
    save("08_quickfix.json", {"meta": {"commands": len(rows), "runs_each": RUNS}, "commands": rows})
    print("saved 08_quickfix.json")


if __name__ == "__main__":
    main()
