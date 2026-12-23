"""Shared helpers for the JSON-failure probes."""
from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def capture(call) -> dict:
    """Run a zero-argument callable; record the outcome or the exception."""
    try:
        value = call()
        return {"ok": True, "value": value}
    except BaseException as exc:  # noqa: BLE001 - recorded, not handled
        record = {"ok": False, "error_type": type(exc).__name__, "error_message": str(exc),
                  "errno": getattr(exc, "errno", None)}
        if isinstance(exc, json.JSONDecodeError):
            record.update({"msg": exc.msg, "lineno": exc.lineno, "colno": exc.colno,
                           "pos": exc.pos, "doc_len": len(exc.doc or "")})
        if isinstance(exc, UnicodeDecodeError):
            record["pos"] = exc.start
        return record


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "elapsed_ms"},
                      sort_keys=True, ensure_ascii=False)


def repeat(produce, runs: int = 7) -> dict:
    """Call `produce()` `runs` times; the first record is kept, plus identical_runs."""
    samples = [produce() for _ in range(runs)]
    identical = sum(1 for sample in samples if signature(sample) == signature(samples[0]))
    record = dict(samples[0])
    record["identical_runs"] = identical
    record["runs"] = samples
    return record


def save(name: str, payload: dict) -> pathlib.Path:
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / name
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out
