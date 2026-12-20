"""Retrieval matrix: 17 cells x 5 fresh interpreters.

Each cell creates one failing task (ValueError('boom')) and reaches it through one path:
await, exception(), result(), a reading done callback, gather (awaited, return_exceptions,
discarded, kept then dropped), TaskGroup, two awaits, a discarded create_task, a kept task
dropped after 50 ms, a callback that ignores the task, cancel() after the task finished,
shield after the outer future was cancelled, and debug mode.
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner  # noqa: E402

ANCHORS = {
    "await_task": None, "exception_call": None, "result_call": None, "callback_reads": None,
    "gather_awaited": None, "gather_return_exceptions": None, "taskgroup_caught": None,
    "double_await": None,
    "bare": "raise", "bare_late": "raise", "kept_then_del": "drop",
    "callback_ignores": "drop", "cancel_after_done": None, "gather_discarded": "raise",
    "gather_kept_then_del": "drop", "shield_cancelled": "raise", "bare_debug": "raise",
}
CELLS = list(ANCHORS)


def extras(cell: str, run: dict) -> dict:
    out = {}
    if cell == "exception_call":
        out["value"] = runner.events(run, "retrieve")[0]["value"]
    if cell == "callback_reads":
        out["callback_exc"] = runner.events(run, "callback")[0]["exc"]
    if cell == "gather_return_exceptions":
        out["types"] = runner.events(run, "results")[0]["types"]
    if cell == "taskgroup_caught":
        out["group_n"] = runner.events(run, "group")[0]["n"]
    if cell == "double_await":
        out["caught"] = len(runner.events(run, "caught"))
    if cell == "cancel_after_done":
        out["cancel_returned"] = runner.events(run, "cancel")[0]["returned"]
    if cell == "callback_ignores":
        out["callback_recorded"] = len(runner.events(run, "callback"))
    if cell == "bare_late":
        out["resume_t"] = runner.events(run, "resume")[0]["t"]
    if cell == "shield_cancelled":
        out["outer_cancelled"] = len(runner.events(run, "outer_cancelled"))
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
        # drop event timestamps of the first run except the headline anchor for readability
        summary["extras_first"] = extras(cell, runs[0])
        keep_ms = []
        if ANCHORS[cell] == "drop":
            for run in runs:
                raised = runner.events(run, "raise")[0]["t"]
                dropped = runner.events(run, "drop")[0]["t"]
                keep_ms.append(round(dropped - raised, 3))
            summary["kept_ms"] = runner.stats(keep_ms)
        cells[cell] = {"summary": summary, "runs": notes}
        print(cell, summary["warnings_counts"], summary["message"],
              summary["delta_ms"], summary.get("kept_ms"))
    out = HERE.parent / "results" / "02_retrieval.json"
    out.write_text(json.dumps({"runs_each": runner.RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
