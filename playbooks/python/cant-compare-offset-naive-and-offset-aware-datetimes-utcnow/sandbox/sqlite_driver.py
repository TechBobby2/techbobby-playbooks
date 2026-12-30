"""Store one datetime in sqlite3 with the default adapter and read it back with PARSE_DECLTYPES."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import warnings
from datetime import datetime, timezone

CASES = {
    "naive": datetime(2026, 12, 30, 12, 0, 0),
    "aware_us0": datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc),
    "aware_us5": datetime(2026, 12, 30, 12, 0, 0, 5, tzinfo=timezone.utc),
}


def main() -> None:
    case = sys.argv[1]
    value = CASES[case]
    handle, path = tempfile.mkstemp(prefix="sqlite-c-", suffix=".db")
    os.close(handle)
    os.unlink(path)
    row = {"case": case, "value_iso": value.isoformat(), "input_tzinfo": str(value.tzinfo)}
    try:
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, at TIMESTAMP)")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            con.execute("INSERT INTO t (at) VALUES (?)", (value,))
            con.commit()
        row["insert_warnings"] = [w.category.__name__ for w in caught]
        row["insert_warning_text"] = str(caught[0].message) if caught else ""
        row["stored_text"] = con.execute("SELECT CAST(at AS TEXT) FROM t").fetchone()[0]
        con.close()

        con = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                got = con.execute("SELECT at FROM t").fetchone()[0]
                row["read_outcome"] = "returned"
                row["read_value_iso"] = got.isoformat()
                row["read_tzinfo"] = str(got.tzinfo)
                row["read_is_naive"] = got.tzinfo is None
            except Exception as exc:                  # noqa: BLE001 - recorded
                row["read_outcome"] = type(exc).__name__
                row["read_message"] = str(exc)
        row["read_warnings"] = [w.category.__name__ for w in caught]
        row["read_warning_text"] = str(caught[0].message) if caught else ""
        con.close()
    finally:
        for leftover in (path, path + "-journal"):
            if os.path.exists(leftover):
                os.unlink(leftover)
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
