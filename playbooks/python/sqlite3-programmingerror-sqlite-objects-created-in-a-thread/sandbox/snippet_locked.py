import os
import sqlite3
import tempfile
import threading

db = os.path.join(tempfile.mkdtemp(), "quickfix.db")
seed = sqlite3.connect(db)
seed.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT)")
seed.executemany("INSERT INTO items(name) VALUES (?)", [("a",), ("b",)])
seed.commit()
seed.close()

conn = sqlite3.connect(db, check_same_thread=False)
lock = threading.Lock()


def worker(name):
    with lock:
        conn.execute("INSERT INTO items(name) VALUES (?)", (name,))
        conn.commit()


threads = [threading.Thread(target=worker, args=(name,)) for name in ("w1", "w2")]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(f"rows={conn.execute('SELECT count(*) FROM items').fetchone()[0]}")
