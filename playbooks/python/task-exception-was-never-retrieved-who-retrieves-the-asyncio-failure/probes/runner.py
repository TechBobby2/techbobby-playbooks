"""Run one case.py cell per fresh interpreter and read its JSON line and stderr."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

CASE = pathlib.Path(__file__).resolve().with_name("case.py")
RUNS_EACH = 35


def stats(values: list[float]) -> dict | None:
    clean = [value for value in values if value is not None]
    if not clean:
        return None
    return {"median": round(statistics.median(clean), 3), "min": round(min(clean), 3),
            "max": round(max(clean), 3), "n": len(clean)}


def run_cell(cell: str, timeout: int = 60) -> dict:
    done = subprocess.run([sys.executable, str(CASE), cell], capture_output=True, text=True,
                          timeout=timeout)
    if done.returncode != 0:
        raise SystemExit(f"case {cell} exited {done.returncode}: {done.stderr[-500:]}")
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    return {"cell": cell, "exit": done.returncode, "stderr": done.stderr,
            "stdout": payload["events"], "post": payload.get("post", {})}


def run_batch(cells: list[str], runs_each: int = RUNS_EACH) -> list[dict]:
    out = []
    for cell in cells:
        for index in range(runs_each):
            run = run_cell(cell)
            run["run"] = index
            out.append(run)
    return out


def events(run: dict, kind: str) -> list[dict]:
    return [item for item in run["stdout"] if item["kind"] == kind]


def first_stderr_line(run: dict) -> str | None:
    lines = [line for line in run["stderr"].splitlines() if line.strip()]
    return lines[0] if lines else None


def summarize_run(run: dict, anchor: str | None = None) -> dict:
    handlers = events(run, "handler")
    raise_events = events(run, "raise")
    note = {
        "warnings": len(handlers),
        "message": handlers[0]["message"] if handlers else None,
        "keys": ",".join(handlers[0]["keys"]) if handlers else None,
        "exc_type": handlers[0].get("exc") if handlers else None,
        "exc_msg": handlers[0].get("exc_msg") if handlers else None,
        "future_type": handlers[0].get("future_type") if handlers else None,
        "repr": handlers[0].get("repr") if handlers else None,
        "source_frames": handlers[0].get("source_frames") if handlers else None,
        "handler_t": handlers[0]["t"] if handlers else None,
        "stderr_len": len(run["stderr"]),
        "stderr_first": first_stderr_line(run),
        "stderr_lines": len([line for line in run["stderr"].splitlines() if line.strip()]),
    }
    if handlers and anchor:
        anchors = events(run, anchor)
        if anchors:
            note["anchor_t"] = anchors[-1]["t"]
            note["delta_ms"] = round(handlers[0]["t"] - anchors[-1]["t"], 3)
    if raise_events:
        note["raise_t"] = raise_events[-1]["t"]
    return note


def summarize_cell(runs: list[dict], anchor: str | None = None) -> dict:
    notes = [summarize_run(run, anchor) for run in runs]
    first = notes[0]
    warnings = [note["warnings"] for note in notes]
    out = {
        "runs": len(notes),
        "warnings_counts": warnings,
        "warnings_median": statistics.median(warnings),
        "message": first["message"],
        "keys": first["keys"],
        "exc_type": first["exc_type"],
        "exc_msg": first["exc_msg"],
        "future_type": first["future_type"],
        "repr": first["repr"],
        "source_frames": first["source_frames"],
        "delta_ms": stats([note.get("delta_ms") for note in notes]),
        "stderr_len": stats([note["stderr_len"] for note in notes]),
        "stderr_first": first["stderr_first"],
        "stderr_lines": stats([note["stderr_lines"] for note in notes]),
    }
    return out
