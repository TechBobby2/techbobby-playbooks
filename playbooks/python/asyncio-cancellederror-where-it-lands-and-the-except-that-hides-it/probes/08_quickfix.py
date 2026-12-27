"""Replay the five shell checks of the quick fix five times each.

    python3 probes/08_quickfix.py    # writes results/08_quickfix.json
"""
from __future__ import annotations

import subprocess

from common import ROOT, save

SANDBOX = ROOT / "sandbox"
COMMANDS = [
    'python3 -c "import sys, asyncio; print(sys.version.split()[0], \' \'.join(c.__name__ for c in '
    'asyncio.CancelledError.__mro__))"',
    "python3 snippet_before.py",
    "python3 snippet_after.py",
    'python3 cancelscope.py --text "asyncio.exceptions.CancelledError" --cancelled no '
    '--cancelling 1 --returned',
    'python3 cancelscope.py --json --text "unhandled errors in a TaskGroup (1 sub-exception)"',
]


def main() -> None:
    runs_each = 5
    rows = []
    for index, command in enumerate(COMMANDS, start=1):
        outputs, statuses, stderrs = [], [], []
        for _ in range(runs_each):
            done = subprocess.run(command, shell=True, cwd=SANDBOX, capture_output=True,
                                  text=True)
            outputs.append(done.stdout.strip())
            statuses.append(done.returncode)
            stderrs.append(done.stderr.strip())
        first = outputs[0].splitlines()[0] if outputs[0] else ""
        stderr_lines = stderrs[0].splitlines() if stderrs[0] else []
        rows.append({
            "index": index, "command": command, "output_first_line": first,
            "stdout": outputs[0], "status": statuses[0], "stderr": stderrs[0],
            "stderr_last": stderr_lines[-1] if stderr_lines else "",
            "identical_runs": sum(1 for out, code, err in zip(outputs, statuses, stderrs)
                                  if (out, code, err) == (outputs[0], statuses[0], stderrs[0])),
            "runs": runs_each, "statuses_identical": len(set(statuses)) == 1,
        })
        print(f"c{index} {rows[-1]['identical_runs']}/{runs_each} exit={statuses[0]} "
              f"{first[:70]!r} stderr_last={rows[-1]['stderr_last']!r}")
    payload = {"meta": {"commands": len(COMMANDS), "runs_each": runs_each}, "commands": rows}
    save("08_quickfix.json", payload)


if __name__ == "__main__":
    main()
