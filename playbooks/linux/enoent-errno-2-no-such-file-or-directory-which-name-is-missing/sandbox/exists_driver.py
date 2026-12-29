"""Experiment C driver: exists(), lexists() and open() on one fixture in a fresh folder.

    python3 exists_driver.py <case_name>
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

CASES = ("normal_file", "missing_file", "broken_symlink", "locked_parent",
         "missing_parent", "unreadable_file")


def _reset(path: pathlib.Path) -> None:
    try:
        if path.is_dir():
            path.chmod(0o755)
        elif path.exists():
            path.chmod(0o644)
    except OSError:
        pass


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        print("usage: exists_driver.py <" + "|".join(CASES) + ">", file=sys.stderr)
        return 2
    name = sys.argv[1]
    target = "data.txt"
    locked = pathlib.Path("locked")
    if name == "normal_file":
        pathlib.Path("data.txt").write_text("payload\n", encoding="utf-8")
    elif name == "missing_file":
        pass
    elif name == "broken_symlink":
        os.symlink("target-nope", "data.txt")
    elif name == "locked_parent":
        locked.mkdir()
        (locked / "data.txt").write_text("payload\n", encoding="utf-8")
        locked.chmod(0o000)
        target = "locked/data.txt"
    elif name == "missing_parent":
        target = "out/a.txt"
    elif name == "unreadable_file":
        pathlib.Path("data.txt").write_text("payload\n", encoding="utf-8")
        pathlib.Path("data.txt").chmod(0o000)

    record = {"case": name, "target": target, "uid": os.getuid(), "euid": os.geteuid(),
              "exists": os.path.exists(target), "lexists": os.path.lexists(target),
              "access_f_ok": os.access(target, os.F_OK)}
    try:
        with open(target, "r", encoding="utf-8") as handle:
            handle.read()
        record.update({"open_ok": True, "open_errno": None, "open_exc": None})
    except OSError as exc:
        record.update({"open_ok": False, "open_errno": exc.errno,
                       "open_exc": type(exc).__name__})
    if name == "locked_parent":
        locked.chmod(0o755)
    if name == "unreadable_file":
        pathlib.Path("data.txt").chmod(0o644)
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
