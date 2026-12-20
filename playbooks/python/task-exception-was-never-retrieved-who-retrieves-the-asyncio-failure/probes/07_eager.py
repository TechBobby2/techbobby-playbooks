"""The eager task factory and the reference graph: 5 cells x 5 fresh interpreters.

eager_loop_create     eager factory, loop.create_task(fail()) discarded
eager_ensure_future   eager factory, asyncio.ensure_future(fail()) discarded
eager_after_suspend   eager factory, discarded task awaits sleep(0.05) before it raises
eager_refs            eager factory, asyncio.create_task(fail()) held, then the gc.get_referrers
                      graph of the finished task is recorded before it is dropped
plain_refs            the same graph for an ordinary (non-eager) finished task
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner  # noqa: E402

ANCHORS = {
    "eager_loop_create": "raise", "eager_ensure_future": "raise",
    "eager_after_suspend": "raise", "eager_refs": "before_collect",
    "plain_refs": "after_wait",
}
CELLS = list(ANCHORS)


def extras(cell: str, run: dict) -> dict:
    out = {}
    created = runner.events(run, "after_create")
    if created:
        out["done_at_create"] = created[0]["done"]
    waited = runner.events(run, "after_wait")
    if waited:
        out["done_at_wait"] = waited[0]["done"]
    graph = runner.events(run, "graph")
    if graph:
        out["frames"] = graph[0]["frames"]
        out["other"] = graph[0]["other"]
        out["chain"] = graph[0]["chain"]
    collects = runner.events(run, "collect")
    if collects:
        out["collected"] = collects[0]["n"]
    kinds = [event["kind"] for event in run["stdout"]]
    handler_at = kinds.index("handler") if "handler" in kinds else None
    collect_at = kinds.index("collect") if "collect" in kinds else None
    before_at = kinds.index("before_collect") if "before_collect" in kinds else None
    if handler_at is not None and before_at is not None:
        out["handler_before_collect"] = handler_at < before_at
        out["handler_during_collect"] = (collect_at is not None
                                         and before_at < handler_at < collect_at)
    else:
        out["handler_before_collect"] = None
        out["handler_during_collect"] = None
    out["event_kinds"] = kinds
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
        print(cell, summary["warnings_counts"], summary["message"], summary["delta_ms"])
        print("   frames:", summary["extras_first"].get("frames"),
              "before_collect:", summary["extras_first"].get("handler_before_collect"),
              "during_collect:", summary["extras_first"].get("handler_during_collect"))
    out = HERE.parent / "results" / "07_eager.json"
    out.write_text(json.dumps({"runs_each": runner.RUNS_EACH, "cells": cells},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", out)


if __name__ == "__main__":
    main()
