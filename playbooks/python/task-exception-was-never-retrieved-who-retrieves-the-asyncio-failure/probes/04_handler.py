"""What the default handler logs, and what a custom handler replaces: 2 cells x 5 runs.

default_logger           no custom handler; a logging.Handler on the "asyncio" logger records
                         the LogRecord, and stderr keeps the default lastResort output
custom_handler_suppresses a custom exception handler is set; stderr must stay empty
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner  # noqa: E402

CELLS = ["default_logger", "default_stderr", "custom_handler_suppresses"]


def main() -> None:
    cells = {}
    for cell in CELLS:
        runs = []
        for index in range(runner.RUNS_EACH):
            run = runner.run_cell(cell)
            run["run"] = index
            runs.append(run)
        summary = runner.summarize_cell(runs, "raise")
        notes = []
        for run in runs:
            note = runner.summarize_run(run, None)
            records = runner.events(run, "logrecord")
            note["logrecord"] = records[0] if records else None
            note["stderr_text"] = run["stderr"]
            note["stderr_lines"] = len([line for line in run["stderr"].splitlines()
                                        if line.strip()])
            note["exit"] = run["exit"]
            notes.append(note)
        summary["logrecord_first"] = notes[0]["logrecord"]
        summary["stderr_text_first"] = notes[0]["stderr_text"]
        summary["stderr_lines"] = runner.stats([note["stderr_lines"] for note in notes])
        cells[cell] = {"summary": summary, "runs": notes}
        print(cell, summary["warnings_counts"], "| record", notes[0]["logrecord"],
              "| stderr lines", [note["stderr_lines"] for note in notes],
              "| stderr first", repr(notes[0]["stderr_text"][:80]))
    out = HERE.parent / "results" / "04_handler.json"
    out.write_text(json.dumps({"runs_each": runner.RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
