"""Run contentcodec.diagnose on every recorded cell body and write results/05_diagnose.json."""
from __future__ import annotations

import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "05_diagnose.json"
sys.path.insert(0, str(ROOT / "sandbox"))
sys.path.insert(0, str(HERE))

import cells  # noqa: E402
import contentcodec  # noqa: E402


def main() -> None:
    specs = cells.build()
    record = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "cells": {}}
    verdicts: dict[str, int] = {}
    for name, spec in specs.items():
        # HEAD and 304 responses send no body: diagnose the bytes that were on the wire.
        report = contentcodec.diagnose(spec["header"], spec["wire_body"])
        record["cells"][name] = report
        verdicts[report["verdict"]] = verdicts.get(report["verdict"], 0) + 1
    record["verdicts"] = verdicts
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, report in record["cells"].items():
        print(f"{name:22} {report['verdict']:22} decoded={report['decoded_bytes']}")
    print("verdicts:", verdicts)


if __name__ == "__main__":
    main()
