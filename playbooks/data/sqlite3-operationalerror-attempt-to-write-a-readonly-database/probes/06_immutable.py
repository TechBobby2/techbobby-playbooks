"""What four ways of reading a WAL database see: normal, mode=ro, immutable=1, after checkpoint.

    python3 probes/06_immutable.py      # writes results/06_immutable.json
"""
from __future__ import annotations

import os
import pathlib
import shutil
import sqlite3
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRATCH = ROOT / "scratch" / "immutable"
RESULTS = ROOT / "results"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common import capture, repeat, save  # noqa: E402

RUNS = 5
COMMITTED = 2
IN_WAL = 2
TOTAL = COMMITTED + IN_WAL


def with_wal(folder: pathlib.Path):
    """A WAL database with two rows checkpointed and two rows still in the -wal file."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    path = folder / "app.db"
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"c{i}",) for i in range(COMMITTED)])
    con.commit()
    con.close()
    holder = sqlite3.connect(path)
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.executemany("INSERT INTO t(v) VALUES(?)", [(f"w{i}",) for i in range(IN_WAL)])
    holder.commit()
    return path, holder


def read_rows(path, uri: str | None = None):
    con = sqlite3.connect(f"file:{path}?{uri}" if uri else str(path), uri=bool(uri))
    try:
        return con.execute("SELECT count(*) FROM t").fetchone()[0]
    finally:
        con.close()


def rows_view(uri: str | None):
    def body():
        path, holder = with_wal(SCRATCH / "rows")
        try:
            return {"rows": read_rows(path, uri)}
        finally:
            holder.close()
            shutil.rmtree(SCRATCH / "rows", ignore_errors=True)
    return body


def write_view(uri: str | None):
    def body():
        path, holder = with_wal(SCRATCH / "write")
        try:
            def run():
                con = sqlite3.connect(f"file:{path}?{uri}" if uri else str(path), uri=bool(uri))
                try:
                    con.execute("INSERT INTO t(v) VALUES('x')")
                    con.commit()
                    return con.total_changes
                finally:
                    con.close()
            return capture(run)
        finally:
            holder.close()
            shutil.rmtree(SCRATCH / "write", ignore_errors=True)
    return body


def checkpointed_view():
    path, holder = with_wal(SCRATCH / "checkpointed")
    try:
        holder.close()                       # last connection closes: SQLite checkpoints and removes -wal
        wal_left = os.path.exists(str(path) + "-wal")
        return {"rows": read_rows(path, "immutable=1"), "wal_left": wal_left}
    finally:
        shutil.rmtree(SCRATCH / "checkpointed", ignore_errors=True)


def main() -> None:
    scratch = SCRATCH
    scratch.mkdir(parents=True, exist_ok=True)
    cells = {}
    cells["normal"] = repeat(rows_view(None), RUNS)
    cells["mode_ro"] = repeat(rows_view("mode=ro"), RUNS)
    cells["immutable"] = repeat(rows_view("immutable=1"), RUNS)
    cells["checkpointed_immutable"] = repeat(checkpointed_view, RUNS)
    cells["normal_write"] = repeat(write_view(None), RUNS)
    cells["immutable_write"] = repeat(write_view("immutable=1"), RUNS)
    cells["mode_ro_write"] = repeat(write_view("mode=ro"), RUNS)
    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "runs_total": len(cells) * RUNS,
                        "committed_rows": COMMITTED, "rows_in_wal": IN_WAL,
                        "total_rows": TOTAL},
               "cells": cells}
    save("06_immutable.json", payload)
    for key, cell in cells.items():
        if "rows" in cell:
            print(f"{key:22} rows={cell['rows']} identical={cell['identical_runs']}/{RUNS}")
        else:
            print(f"{key:22} ok={cell.get('ok')} {cell.get('sqlite_errorname')} "
                  f"code={cell.get('sqlite_errorcode')} identical={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
