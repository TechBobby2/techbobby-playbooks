"""pandas on this host: the same naive/aware split, measured in a fresh child interpreter."""
from __future__ import annotations

import json

import pandas as pd


def main() -> None:
    ts = pd.Timestamp("2026-12-30 12:00:00")
    localized = ts.tz_localize("UTC")
    converted = localized.tz_convert("Asia/Seoul")
    row = {
        "pandas": pd.__version__,
        "naive_tzinfo": str(ts.tzinfo),
        "localized_repr": repr(localized),
        "localized_iso": localized.isoformat(),
        "converted_repr": repr(converted),
        "converted_iso": converted.isoformat(),
        "lt_outcome": "",
        "lt_message": "",
        "eq_outcome": "",
    }
    try:
        ts < localized
        row["lt_outcome"] = "returned"
    except Exception as exc:                      # noqa: BLE001 - recorded
        row["lt_outcome"] = type(exc).__name__
        row["lt_message"] = str(exc)
    try:
        row["eq_outcome"] = repr(ts == localized)
    except Exception as exc:                      # noqa: BLE001 - recorded
        row["eq_outcome"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
