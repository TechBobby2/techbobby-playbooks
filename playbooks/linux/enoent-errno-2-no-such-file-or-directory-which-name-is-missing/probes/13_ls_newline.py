#!/usr/bin/env python3
"""What GNU ls prints for a file name that contains a newline, and for the fixture's name.

Five runs in fresh temporary folders. Each run creates a file whose real name is
"nl.txt" + newline and a plain "data.txt", then runs ls on a pty (terminal), ls piped to a
pipe, ls -b and --quoting-style=shell-escape, and records the exact bytes.
"""
from __future__ import annotations

import json
import os
import pathlib
import platform
import pty
import shutil
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_ls_newline.json"
RUNS = 5
NL_NAME = "nl.txt\n"


def run_pty(argv: list[str], cwd: str) -> bytes:
    master, slave = pty.openpty()
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave,
                            close_fds=True, cwd=cwd)
    os.close(slave)
    chunks = []
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        chunks.append(chunk)
    os.close(master)
    proc.wait(timeout=30)
    return b"".join(chunks)


def run_pipe(argv: list[str], cwd: str | None = None) -> bytes:
    done = subprocess.run(argv, capture_output=True, timeout=30, cwd=cwd)
    return done.stdout


def run_once() -> dict:
    folder = tempfile.mkdtemp(prefix="enoent-ls-")
    try:
        pathlib.Path(folder, NL_NAME).write_text("x", encoding="utf-8")
        pathlib.Path(folder, "data.txt").write_text("x", encoding="utf-8")
        row = {
            "listdir": sorted(repr(entry) for entry in os.listdir(folder)),
            "tty_ls": run_pty(["ls"], folder).decode("latin-1"),
            "pipe_ls": run_pipe(["ls"], folder).decode("latin-1"),
            "ls_b": run_pipe(["ls", "-b"], folder).decode("latin-1"),
            "shell_escape": run_pipe(["ls", "--quoting-style=shell-escape"],
                                     folder).decode("latin-1"),
            "wanted_repr": repr("data.txt\n"),
            "data_txt_exists": os.path.exists(os.path.join(folder, "data.txt")),
        }
        try:
            open(os.path.join(folder, "data.txt\n")).close()
            row["open_newline"] = "opened"
        except OSError as exc:
            row["open_newline"] = f"errno {exc.errno} {type(exc).__name__}"
        return row
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    version = run_pipe(["ls", "--version"]).decode().splitlines()[0]
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    record = {
        "meta": {"python": platform.python_version(), "runs_each": RUNS,
                 "ls_version": version, "name": "nl.txt + newline"},
        "first": first, "runs": runs,
        "summary": {"runs": RUNS, "identical": sum(1 for key in keys if key == keys[0]),
                    "ls_version": version, "tty_ls": first["tty_ls"],
                    "pipe_ls": first["pipe_ls"], "ls_b": first["ls_b"],
                    "shell_escape": first["shell_escape"],
                    "open_newline": first["open_newline"]},
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["meta"], indent=1))
    print(json.dumps(first, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
