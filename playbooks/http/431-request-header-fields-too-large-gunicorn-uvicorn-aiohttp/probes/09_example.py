"""Record headroom.py's output for an 8,200-byte header: one over-budget and one fine."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_example.json"
MODULE = ROOT / "sandbox" / "headroom.py"

SCENARIO = ["--line", "42", "--field", "8200", "--count", "30", "--total", "8400"]
FITS = ["--line", "42", "--field", "4000", "--count", "30", "--total", "4200"]


def run(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, str(MODULE), *args], capture_output=True, text=True,
                          timeout=30)
    return {"rc": done.returncode, "out": done.stdout.strip(), "err": done.stderr.strip()}


def main() -> None:
    over = run(SCENARIO)
    fits = run(FITS)
    record = {"scenario": SCENARIO, "over": over, "fits": fits,
              "combined": over["out"], "combined_fits": fits["out"]}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(over["out"])
    print("rc", over["rc"])
    print(fits["out"])
    print("rc", fits["rc"])


if __name__ == "__main__":
    main()
