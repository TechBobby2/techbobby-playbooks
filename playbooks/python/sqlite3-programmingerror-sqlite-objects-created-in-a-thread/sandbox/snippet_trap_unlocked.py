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
inserted = threading.Event()
rolled = threading.Event()


def writer():
    conn.execute("INSERT INTO items(name) VALUES ('A')")
    inserted.set()
    rolled.wait()


def rollbacker():
    inserted.wait()
    conn.rollback()
    rolled.set()


first = threading.Thread(target=writer)
second = threading.Thread(target=rollbacker)
first.start()
second.start()
first.join()
second.join()
print(f"rows={conn.execute('SELECT count(*) FROM items').fetchone()[0]}")
