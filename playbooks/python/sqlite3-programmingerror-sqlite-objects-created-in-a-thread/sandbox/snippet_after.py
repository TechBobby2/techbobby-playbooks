import os
import sqlite3
import sys
import tempfile
import threading

db = os.path.join(tempfile.mkdtemp(), "quickfix.db")
seed = sqlite3.connect(db)
seed.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT)")
seed.executemany("INSERT INTO items(name) VALUES (?)", [("a",), ("b",)])
seed.commit()
seed.close()

conn = sqlite3.connect(db, check_same_thread=False)

result = {}


def worker():
    try:
        result["rows"] = conn.execute("SELECT count(*) FROM items").fetchone()[0]
    except sqlite3.Error as exc:
        result["error"] = f"{type(exc).__name__}: {str(exc).split('.')[0]}"


thread = threading.Thread(target=worker, name="worker-1")
thread.start()
thread.join()
if "error" in result:
    print(result["error"])
    sys.exit(1)
print(f"rows={result['rows']} thread={thread.name}")
