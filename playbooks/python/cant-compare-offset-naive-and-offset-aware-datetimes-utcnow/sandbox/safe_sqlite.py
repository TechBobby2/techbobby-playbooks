import sqlite3
from datetime import datetime, timedelta, timezone


def adapt_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("refusing to store a naive datetime")
    return value.astimezone(timezone.utc).isoformat()


def convert_utc(raw: bytes) -> datetime:
    return datetime.fromisoformat(raw.decode())


sqlite3.register_adapter(datetime, adapt_utc)
sqlite3.register_converter("timestamp", convert_utc)

KST = timezone(timedelta(hours=9))
con = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
con.execute("CREATE TABLE t (at TIMESTAMP)")
con.execute("INSERT INTO t (at) VALUES (?)",
            (datetime(2026, 12, 30, 21, 0, tzinfo=KST),))
print("stored:", con.execute("SELECT CAST(at AS TEXT) FROM t").fetchone()[0])
row = con.execute("SELECT at FROM t").fetchone()[0]
print("read back:", row.isoformat(), "tzinfo:", row.tzinfo)
con.close()
