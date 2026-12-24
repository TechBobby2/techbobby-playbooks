import sqlite3

from sqlguard import explain


def write(db_path: str, sql: str, params: tuple = (), timeout: float = 5.0) -> int:
    """Run one write and commit; log the one-line cause of any SQLite error, then re-raise.

    The whole call is covered: connect() (CANTOPEN 14), the statement (READONLY 8, NOTADB 26)
    and commit() (BUSY 5). The connection is always closed and a failed transaction is rolled
    back, so a retry starts clean.
    """
    con = None
    try:
        con = sqlite3.connect(db_path, timeout=timeout)
        count = con.execute(sql, params).rowcount
        con.commit()
        return count
    except sqlite3.Error as exc:
        print(explain(exc, db_path, con))
        if con is not None:
            try:
                con.rollback()
            except sqlite3.Error:
                pass
        raise
    finally:
        if con is not None:
            con.close()
