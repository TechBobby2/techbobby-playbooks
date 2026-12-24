"""Record sqlguard.py output for the examples in the article.

    python3 probes/11_example.py        # writes results/11_example.json
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "11_example.json"
BASE = pathlib.Path("/tmp/tb-app")


def run(args: list[str]) -> tuple[str, int]:
    done = subprocess.run([sys.executable, str(ROOT / "sandbox" / "sqlguard.py"), *args],
                          capture_output=True, cwd=ROOT)
    return (done.stdout + done.stderr).decode("utf-8").rstrip("\n"), done.returncode


def make(path: pathlib.Path, rows: int = 3) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(rows)])
    con.commit()
    con.close()


def main() -> None:
    shutil.rmtree(BASE, ignore_errors=True)
    BASE.mkdir(parents=True)
    path = BASE / "app.db"
    make(path)

    writable_out, writable_code = run([str(path)])

    os.chmod(path, 0o444)
    readonly_out, readonly_code = run([str(path)])
    os.chmod(path, 0o644)

    os.chmod(BASE, 0o555)
    try:
        con = sqlite3.connect(path)
        try:
            con.execute("INSERT INTO t(v) VALUES('x')")
            con.commit()
            explain_line = ""
        except sqlite3.OperationalError as exc:
            sys.path.insert(0, str(ROOT / "sandbox"))
            import sqlguard
            explain_line = sqlguard.explain(exc, str(path), con)
        con.close()
    finally:
        os.chmod(BASE, 0o755)

    payload = {
        "command": "python3 sqlguard.py /tmp/tb-app/app.db",
        "writable": writable_out, "writable_exit": writable_code,
        "readonly": readonly_out, "readonly_exit": readonly_code,
        "explain": explain_line,
        "explain_dir": "/tmp/tb-app",
        "verify": "explain mentions the directory is not writable: "
                  + str("not writable" in explain_line),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("--- writable exit", writable_code)
    print(writable_out)
    print("--- readonly exit", readonly_code)
    print(readonly_out)
    print("--- explain")
    print(explain_line)
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    main()
