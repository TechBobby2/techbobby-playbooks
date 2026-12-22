"""Record the output probes/example_scan.py prints, for the text block in section 9.

    python3 probes/06_example.py     # writes results/06_example.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_example.json"


def main() -> None:
    done = subprocess.run([sys.executable, str(HERE / "example_scan.py")],
                          capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise SystemExit(done.stderr)
    record = {"stdout": done.stdout, "stderr": done.stderr, "returncode": done.returncode}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(done.stdout)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
