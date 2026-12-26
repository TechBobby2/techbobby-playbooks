"""Run the Before and After quick-fix scripts five times each and diff them.

    python3 probes/10_snippets.py    # writes results/10_snippets.json
"""
from __future__ import annotations

import difflib
import subprocess
import sys

from common import ROOT, save

SANDBOX = ROOT / "sandbox"


def run_script(name: str, runs: int) -> dict:
    outputs, statuses, stderrs = [], [], []
    for _ in range(runs):
        done = subprocess.run([sys.executable, name], cwd=SANDBOX, capture_output=True,
                              text=True, timeout=30)
        outputs.append(done.stdout.strip())
        statuses.append(done.returncode)
        stderrs.append(done.stderr.strip())
    lines = outputs[0].splitlines() if outputs[0] else []
    stderr_lines = stderrs[0].splitlines() if stderrs[0] else []
    return {
        "runs": runs, "returncode": statuses[0], "stdout": outputs[0],
        "stdout_lines": lines, "stderr_lines": len(stderr_lines),
        "stderr_first": stderr_lines[0] if stderr_lines else "",
        "stderr_last": stderr_lines[-1] if stderr_lines else "",
        "identical_runs": outputs.count(outputs[0]) if len(set(statuses)) == 1 else 0,
    }


def main() -> None:
    runs = 5
    before = run_script("snippet_before.py", runs)
    after = run_script("snippet_after.py", runs)
    before_lines = (SANDBOX / "snippet_before.py").read_text().splitlines()
    after_lines = (SANDBOX / "snippet_after.py").read_text().splitlines()
    diff_lines = [i + 1 for i, (a, b) in enumerate(zip(before_lines, after_lines)) if a != b]
    unified = list(difflib.unified_diff(before_lines, after_lines, "before", "after",
                                        lineterm=""))
    payload = {
        "meta": {"files": 2, "runs_each": runs, "diff_lines": diff_lines,
                 "total_lines": len(after_lines),
                 "identical_files": before["identical_runs"] == runs
                 and after["identical_runs"] == runs},
        "files": {"before": before, "after": after},
        "diff": unified,
    }
    save("10_snippets.json", payload)
    print(f"before: {before['stdout']!r} ({before['identical_runs']}/{runs})")
    print(f"after:  {after['stdout']!r} ({after['identical_runs']}/{runs})")
    print(f"diff lines: {diff_lines} of {len(after_lines)}")


if __name__ == "__main__":
    main()
