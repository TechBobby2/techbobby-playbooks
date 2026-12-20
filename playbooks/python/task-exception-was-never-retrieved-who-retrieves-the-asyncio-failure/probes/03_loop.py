"""Loop lifecycle: 8 cells x 5 fresh interpreters.

run_exit_pending      a task awaiting sleep(10) is still there when main() returns to asyncio.run
run_exit_stubborn     a task catches CancelledError and raises ValueError during that shutdown
queue_gc              a task blocked on a local Queue() with no stored reference, then gc.collect()
run_until_complete    a discarded failing task on a manual loop, closed right after
kept_until_exit       the only reference is a module-level list the program never clears
kept_after_run_cleared  the same list cleared after asyncio.run returned
eager_discarded       eager_task_factory, a coroutine that raises before its first await
eager_kept_del        eager_task_factory, the task kept then deleted and collected
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner  # noqa: E402

ANCHORS = {
    "run_exit_pending": None, "run_exit_stubborn": "cancel_caught",
    "queue_gc": "before_collect", "run_until_complete": "raise", "kept_until_exit": None,
    "kept_after_run_cleared": "after_run", "eager_discarded": "before_collect",
    "eager_kept_del": "before_collect",
}
CELLS = list(ANCHORS)


def stderr_notes(run: dict) -> dict:
    lines = [line for line in run["stderr"].splitlines() if line.strip()]
    handlers = [line for line in lines if line.startswith("TB_HANDLER ")]
    after = [line for line in lines if line == "TB_AFTER_RUN"]
    handler_after_run = None
    if handlers and after:
        handler_after_run = lines.index(handlers[0]) > lines.index("TB_AFTER_RUN")
    return {"stderr_lines": len(lines), "handler_lines": len(handlers),
            "message": handlers[0][len("TB_HANDLER "):] if handlers else None,
            "after_run_marker": bool(after), "handler_after_run": handler_after_run,
            "stderr_sequence": lines[:4]}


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
            note["exit"] = run["exit"]
            note["post"] = run.get("post", {})
            note["events"] = run["stdout"]
            if cell == "kept_until_exit":
                st = stderr_notes(run)
                note.update(st)
                note["warnings"] = st["handler_lines"]
                note["message"] = st["message"]
            notes.append(note)
        summary["extras_first"] = {key: notes[0].get(key) for key in
                                   ("post", "handler_lines", "handler_after_run",
                                    "stderr_sequence")}
        if cell == "kept_until_exit":
            summary["message"] = notes[0]["message"]
            summary["warnings_counts"] = [note["warnings"] for note in notes]
            summary["stderr_sequence"] = notes[0]["stderr_sequence"]
            summary["handler_after_run"] = notes[0]["handler_after_run"]
        if cell in ("run_exit_pending", "run_exit_stubborn"):
            summary["post_first"] = notes[0]["post"]
        cells[cell] = {"summary": summary, "runs": notes}
        print(cell, summary["warnings_counts"], "|", summary.get("message"),
              "| delta", summary["delta_ms"], "|", summary.get("extras_first", {}).get("post"))
    out = HERE.parent / "results" / "03_loop.json"
    out.write_text(json.dumps({"runs_each": runner.RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
