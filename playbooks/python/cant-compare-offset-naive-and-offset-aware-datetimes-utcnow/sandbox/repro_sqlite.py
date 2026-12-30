import sqlite3
from datetime import datetime, timezone

con = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
con.execute("CREATE TABLE t (at TIMESTAMP)")
con.execute("INSERT INTO t (at) VALUES (?)",
            (datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc),))
print("stored:", con.execute("SELECT CAST(at AS TEXT) FROM t").fetchone()[0])
try:
    print(con.execute("SELECT at FROM t").fetchone()[0])
except ValueError as exc:
    print("read ->", type(exc).__name__, exc)
con.close()
