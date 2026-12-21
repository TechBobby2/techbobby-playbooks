"""Record the output of probes/example_plan.py, run from this runner (shell, runner, script).

    python3 probes/06_example.py     # writes results/06_example.json
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_example.json"


def main() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "sandbox") + os.pathsep + env.get("PYTHONPATH", "")
    done = subprocess.run([sys.executable, str(HERE / "example_plan.py")], cwd=ROOT,
                          env=env, capture_output=True, text=True)
    record = {"command": "python3 example_plan.py (PYTHONPATH=sandbox)",
              "returncode": done.returncode, "stdout": done.stdout, "stderr": done.stderr}
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(done.stdout, end="")
    if done.returncode != 0:
        raise SystemExit(done.stderr)


if __name__ == "__main__":
    main()
