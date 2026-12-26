"""Replay the five shell checks of the quick fix five times each.

    python3 probes/08_quickfix.py    # writes results/08_quickfix.json
"""
from __future__ import annotations

import subprocess

from common import ROOT, save

SANDBOX = ROOT / "sandbox"
COMMANDS = [
    'python3 -c "import os; print(os.getuid())"',
    "python3 snippet_before.py | head -1",
    "python3 snippet_after.py | head -1",
    'python3 eperm.py --text "[Errno 1] Operation not permitted" --cap CAP_NET_RAW '
    "--status /proc/self/status | head -1",
    'python3 eperm.py --json --text "[Errno 13] Permission denied"',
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
        rows.append({
            "index": index, "command": command, "output_first_line": first,
            "stdout": outputs[0], "status": statuses[0], "stderr": stderrs[0],
            "identical_runs": outputs.count(outputs[0]), "runs": runs_each,
            "statuses_identical": len(set(statuses)) == 1,
        })
        print(f"c{index} {rows[-1]['identical_runs']}/{runs_each} exit={statuses[0]} "
              f"{first[:80]}")
    payload = {"meta": {"commands": len(COMMANDS), "runs_each": runs_each}, "commands": rows}
    save("08_quickfix.json", payload)


if __name__ == "__main__":
    main()
