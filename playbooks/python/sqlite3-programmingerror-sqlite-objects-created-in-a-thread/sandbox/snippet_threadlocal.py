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

local = threading.local()


def worker(name):
    local.conn = sqlite3.connect(db)
    local.conn.execute("INSERT INTO items(name) VALUES (?)", (name,))
    local.conn.commit()
    local.conn.close()


threads = [threading.Thread(target=worker, args=(name,)) for name in ("w1", "w2")]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
count = sqlite3.connect(db)
print(f"rows={count.execute('SELECT count(*) FROM items').fetchone()[0]}")
