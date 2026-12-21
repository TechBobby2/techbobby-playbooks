"""Record the stdout of probes/example_decode.py into results/06_example.json."""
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
    env["PYTHONPATH"] = f"{ROOT / 'sandbox'}:{HERE}"
    done = subprocess.run([sys.executable, str(HERE / "example_decode.py")],
                          capture_output=True, text=True, env=env, cwd=ROOT)
    if done.returncode != 0:
        raise SystemExit(done.stderr)
    OUT.write_text(json.dumps({"script": "probes/example_decode.py",
                               "stdout": done.stdout.rstrip("\n") + "\n"}, indent=1) + "\n",
                   encoding="utf-8")
    print(done.stdout)


if __name__ == "__main__":
    main()
