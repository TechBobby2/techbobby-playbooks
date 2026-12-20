"""Await cancellation: 3 direct cells x 5 fresh interpreters.

The three cells cancel a task that is awaiting another task, without shield():
await_cancel_direct     cancelled while awaiting the inner task directly
await_cancel_stubborn   the inner task catches the CancelledError and raises ValueError
await_cancel_wait       cancelled while awaiting the inner task through asyncio.wait()
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner  # noqa: E402

ANCHORS = {
    "await_cancel_direct": None, "await_cancel_stubborn": None, "await_cancel_wait": "raise",
}
CELLS = list(ANCHORS)


def extras(cell: str, run: dict) -> dict:
    out = {}
    cancels = runner.events(run, "cancel")
    if cancels:
        out["cancel_returned"] = cancels[0]["returned"]
    out["await_cancelled"] = len(runner.events(run, "await_cancelled"))
    out["outer_cancelled"] = len(runner.events(run, "outer_cancelled"))
    out["outer_returned"] = len(runner.events(run, "outer_returned"))
    value_errors = runner.events(run, "outer_value_error")
    if value_errors:
        out["outer_value_error"] = value_errors[0]["message"]
    states = runner.events(run, "states")
    if states:
        out["state"] = {key: states[0][key] for key in
                        ("inner_done", "inner_cancelled", "outer_done", "outer_cancelled")}
    out["wait_returned"] = len(runner.events(run, "wait_returned"))
    out["drop"] = len(runner.events(run, "drop"))
    out["event_kinds"] = [event["kind"] for event in run["stdout"]]
    return out


def main() -> None:
    cells = {}
    for cell in CELLS:
        runs = []
        for index in range(runner.RUNS_EACH):
            run = runner.run_cell(cell)
            run["run"] = index
            runs.append(run)
        summary = runner.summarize_cell(runs, ANCHORS[cell])
        notes = []
        for run in runs:
            note = runner.summarize_run(run, ANCHORS[cell])
            note.update(extras(cell, run))
            note["exit"] = run["exit"]
            note["stderr_text"] = run["stderr"]
            notes.append(note)
        summary["extras_first"] = extras(cell, runs[0])
        cells[cell] = {"summary": summary, "runs": notes}
        print(cell, summary["warnings_counts"], summary["message"], summary["delta_ms"],
              summary["extras_first"])
    out = HERE.parent / "results" / "05_await_cancel.json"
    out.write_text(json.dumps({"runs_each": runner.RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
