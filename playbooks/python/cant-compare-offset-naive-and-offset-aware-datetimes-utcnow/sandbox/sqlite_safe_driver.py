"""Store and read back one datetime with a custom adapter/converter pair, or an integer epoch."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import warnings
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
KST = timezone(timedelta(hours=9))

ADAPTER_CASES = {
    "aware_us0": datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC),
    "aware_us5": datetime(2026, 12, 30, 12, 0, 0, 5, tzinfo=UTC),
    "aware_kst": datetime(2026, 12, 30, 21, 0, 0, tzinfo=KST),
    "naive_refused": datetime(2026, 12, 30, 12, 0, 0),
}


def adapt_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("refusing to store a naive datetime")
    return value.astimezone(timezone.utc).isoformat()


def convert_utc(raw: bytes) -> datetime:
    return datetime.fromisoformat(raw.decode())


def adapter_case(case: str, path: str) -> dict:
    value = ADAPTER_CASES[case]
    row = {"case": case, "value_iso": value.isoformat(), "input_tzinfo": str(value.tzinfo)}
    sqlite3.register_adapter(datetime, adapt_utc)
    sqlite3.register_converter("timestamp", convert_utc)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, at TIMESTAMP)")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            con.execute("INSERT INTO t (at) VALUES (?)", (value,))
            con.commit()
            row["read_outcome"] = "stored"
            row["stored_text"] = con.execute("SELECT CAST(at AS TEXT) FROM t").fetchone()[0]
        except Exception as exc:                      # noqa: BLE001 - recorded
            row["read_outcome"] = type(exc).__name__
            row["error"] = str(exc)
    row["insert_warnings"] = [w.category.__name__ for w in caught]
    con.close()
    if row["read_outcome"] == "stored":
        con = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            got = con.execute("SELECT at FROM t").fetchone()[0]
        con.close()
        row["read_value_iso"] = got.isoformat()
        row["read_tzinfo"] = str(got.tzinfo)
        row["read_is_naive"] = got.tzinfo is None
        row["read_warnings"] = [w.category.__name__ for w in caught]
    return row


def epoch_case(path: str) -> dict:
    value = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
    epoch = int(value.timestamp())
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, at INTEGER)")
    con.execute("INSERT INTO t (at) VALUES (?)", (epoch,))
    con.commit()
    stored = con.execute("SELECT CAST(at AS TEXT) FROM t").fetchone()[0]
    con.close()
    con = sqlite3.connect(path)
    got = datetime.fromtimestamp(con.execute("SELECT at FROM t").fetchone()[0], timezone.utc)
    con.close()
    return {"case": "epoch", "epoch": epoch, "stored_text": str(stored),
            "read_outcome": "returned", "read_value_iso": got.isoformat(),
            "read_tzinfo": str(got.tzinfo), "read_is_naive": got.tzinfo is None,
            "warnings": []}


def main() -> None:
    case = sys.argv[1]
    handle, path = tempfile.mkstemp(prefix="sqlite-safe-", suffix=".db")
    os.close(handle)
    os.unlink(path)
    try:
        row = epoch_case(path) if case == "epoch" else adapter_case(case, path)
    finally:
        for leftover in (path, path + "-journal"):
            if os.path.exists(leftover):
                os.unlink(leftover)
    row["tz"] = os.environ.get("TZ", "")
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
