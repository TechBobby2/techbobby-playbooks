"""Run the quick fix's two files as scripts, five times each.

    python3 probes/10_snippets.py    # writes results/10_snippets.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

from common import save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
RUNS = 5


def run_script(name: str) -> dict:
    proc = subprocess.run([sys.executable, name], cwd=SANDBOX, capture_output=True, text=True,
                          timeout=60)
    stderr = proc.stderr.replace(str(SANDBOX), "<sandbox>").strip()
    lines = [line for line in stderr.splitlines() if line.strip()]
    return {"returncode": proc.returncode, "stdout": proc.stdout.strip(), "stderr": stderr,
            "stderr_lines": len(lines),
            "stderr_first": lines[0] if lines else "",
            "stderr_last": lines[-1] if lines else ""}


def main() -> None:
    files = {}
    for key, name in (("before", "snippet_before.py"), ("after", "snippet_after.py")):
        runs = [run_script(name) for _ in range(RUNS)]
        base = json.dumps(runs[0], sort_keys=True)
        identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == base)
        record = dict(runs[0])
        record.update({"file": name, "runs": RUNS, "identical_runs": identical})
        files[key] = record
        print(f"{key:6} rc={record['returncode']} stdout={record['stdout']!r} "
              f"identical={identical}/{RUNS}")
    if files["before"]["returncode"] != 0 or files["after"]["returncode"] != 0:
        raise SystemExit("a snippet exited nonzero")
    if not files["before"]["stdout"].startswith("413 Request Entity Too Large"):
        raise SystemExit(f"before printed {files['before']['stdout']!r}")
    if files["before"]["stderr"]:
        raise SystemExit(f"before wrote stderr {files['before']['stderr']!r}")
    if files["after"]["stdout"] != '200 OK {"bytes": 1500}' or files["after"]["stderr"]:
        raise SystemExit(f"after printed stdout={files['after']['stdout']!r} "
                         f"stderr={files['after']['stderr']!r}")
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    diff = [index for index, (left, right) in enumerate(zip(before, after), start=1)
            if left != right]
    if len(before) != len(after) or len(diff) != 1:
        raise SystemExit(f"the snippets differ on lines {diff}")
    save("10_snippets.json", {"meta": {"files": 2, "runs_each": RUNS, "diff_lines": diff},
                              "files": files})


if __name__ == "__main__":
    main()
