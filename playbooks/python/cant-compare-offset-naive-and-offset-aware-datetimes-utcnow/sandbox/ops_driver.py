"""Run one operation on a naive and an aware datetime that name the same instant."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone


def pair() -> tuple[datetime, datetime]:
    naive = datetime(2026, 12, 30, 12, 0, 0)
    aware = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    return naive, aware


def perform(op: str):
    naive, aware = pair()
    if op == "lt":
        return naive < aware
    if op == "sub":
        return aware - naive
    if op == "eq":
        return naive == aware
    if op == "in":
        return naive in [aware]
    if op == "sorted":
        return sorted([aware, naive])
    if op == "max":
        return max(naive, aware)
    if op == "dict":
        return {aware: "aware"}[naive]
    raise SystemExit(f"unknown op {op}")


SYMBOL = {"lt": "<", "sub": "-", "eq": "==", "in": "in", "sorted": "sorted()",
          "max": "max()", "dict": "dict lookup"}


def main() -> None:
    op = sys.argv[1]
    naive, aware = pair()
    row = {"op": op, "symbol": SYMBOL[op],
           "naive": naive.isoformat(), "aware": aware.isoformat()}
    try:
        value = perform(op)
        row["outcome"] = "returned"
        row["value_repr"] = repr(value)
    except Exception as exc:                      # noqa: BLE001 - recorded
        row["outcome"] = type(exc).__name__
        row["message"] = str(exc)
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
