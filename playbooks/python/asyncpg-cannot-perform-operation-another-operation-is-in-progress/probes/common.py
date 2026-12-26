"""Shared helpers for the asyncpg connection probes: describe exceptions, summarise timings, save JSON."""
from __future__ import annotations

import json
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def describe(exc: BaseException, limit: int = 160) -> dict:
    """The parts of an exception a log line would carry."""
    message = getattr(exc, "message", None)
    text = " ".join(str(exc).split())
    if message:
        first = " ".join(str(message).split())
    else:
        first = text.splitlines()[0] if text else ""
    return {
        "class": type(exc).__name__,
        "message": first[:limit],
        "sqlstate": getattr(exc, "sqlstate", None),
        "detail": getattr(exc, "detail", None),
        "hint": getattr(exc, "hint", None),
        "has_sqlstate_attr": hasattr(exc, "sqlstate"),
    }


def summarise(values: list[float], digits: int = 2) -> dict:
    if not values:
        return {"median": 0.0, "min": 0.0, "max": 0.0, "n": 0}
    return {"median": round(statistics.median(values), digits),
            "min": round(min(values), digits), "max": round(max(values), digits),
            "n": len(values)}


def save(name: str, payload: dict) -> pathlib.Path:
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / name
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out
