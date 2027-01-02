import sqlite3

from fastapi import Depends, FastAPI

DB = "app.db"
app = FastAPI()


def init_db():
    conn = sqlite3.connect(DB)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.commit()
    finally:
        conn.close()


init_db()


def get_db():
    conn = sqlite3.connect(DB, check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()


@app.get("/items")
def list_items(conn: sqlite3.Connection = Depends(get_db)):
    return conn.execute("SELECT id, name FROM items ORDER BY id").fetchall()


@app.post("/items/{name}")
def add_item(name: str, conn: sqlite3.Connection = Depends(get_db)):
    with conn:
        conn.execute("INSERT INTO items(name) VALUES (?)", (name,))
    return {"name": name}
