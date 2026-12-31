"""Sync one profile twice; the second insert hits the UNIQUE index on email."""
import os
import sqlite3
import tempfile

filedir = tempfile.mkdtemp()
db = os.path.join(filedir, "app.db")
con = sqlite3.connect(db)
con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT)")


def sync_profile(email: str, name: str) -> None:
    """Store one profile; the email column carries a UNIQUE constraint."""
    try:
        con.execute("INSERT INTO users (email, name) VALUES (?, ?)", (email, name))
    except sqlite3.IntegrityError:
        con.execute("UPDATE users SET name = ? WHERE email = ?", (name, email))
    con.commit()


sync_profile("ada@example.com", "Ada")
sync_profile("ada@example.com", "Ada L.")

row = con.execute("SELECT email, name FROM users").fetchone()
print(f"users: {con.execute('SELECT count(*) FROM users').fetchone()[0]} rows, "
      f"{row[0]} -> {row[1]}")
con.close()
os.remove(db)
os.rmdir(filedir)
