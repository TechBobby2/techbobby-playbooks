#!/usr/bin/env python3
"""Edge inputs for enoent.diagnose(): bytes names, loops, locked folders, literal '~'.

Every case is built in a fresh temporary folder; the temporary path is replaced with
``<temp>`` in the recorded detail and suggestion so the record is the same on every host.
"""
from __future__ import annotations

import errno as errno_mod
import json
import os
import pathlib
import platform
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_edges.json"
sys.path.insert(0, str(ROOT / "sandbox"))

import enoent  # noqa: E402


def case(name: str, expected: str, fn) -> dict:
    verdict = fn()
    returned = {key: verdict.get(key) for key in
                ("errno", "filename", "call", "lexists", "exists", "kind", "detail",
                 "suggestion")}
    return {"case": name, "expected": expected, "skipped": False,
            "ok": verdict.get("kind") == expected, **returned}


def main() -> None:
    base = pathlib.Path(tempfile.mkdtemp(prefix="enoent-edges-"))
    old_cwd = os.getcwd()
    old_home = os.environ.get("HOME")
    os.chdir(base)
    cases: list[dict] = []
    locked = base / "locked"

    def clean(text: str | None) -> str | None:
        return text.replace(str(base), "<temp>") if isinstance(text, str) else text

    try:
        pathlib.Path("data.txt").write_text("payload\n", encoding="utf-8")
        os.mkdir("~")
        os.symlink("loop", "loop")
        locked.mkdir()
        (locked / "data.txt").write_text("payload\n", encoding="utf-8")

        home = base / "home"
        home.mkdir()
        (home / "data.txt").write_text("payload\n", encoding="utf-8")

        cases.append(case("bytes_missing", "missing-file",
                          lambda: enoent.diagnose(2, b"missing.txt")))
        cases.append(case("bytes_empty", "empty-path", lambda: enoent.diagnose(2, b"")))
        cases.append(case("pathlike_missing", "missing-file",
                          lambda: enoent.diagnose(2, pathlib.Path("missing.txt"))))
        cases.append(case("embedded_nul", "unclassified",
                          lambda: enoent.diagnose(2, "da\x00ta.txt")))
        cases.append(case("loop_errno40", "not-enoent",
                          lambda: enoent.diagnose(errno_mod.ELOOP, "loop")))
        cases.append(case("loop_errno2", "unclassified",
                          lambda: enoent.diagnose(2, "loop")))
        cases.append(case("eacces_errno13", "not-enoent",
                          lambda: enoent.diagnose(errno_mod.EACCES, "locked/data.txt")))
        os.chmod(locked, 0)
        cases.append(case("locked_parent_errno2", "unclassified",
                          lambda: enoent.diagnose(2, "locked/data.txt")))
        os.chmod(locked, 0o755)
        cases.append(case("literal_tilde_dir", "tilde-not-expanded",
                          lambda: enoent.diagnose(2, "~/data.txt")))
        os.environ["HOME"] = str(home)
        cases.append(case("tilde_expanded_exists", "tilde-not-expanded",
                          lambda: enoent.diagnose(2, "~/data.txt")))
        cases.append(case("trailing_newline_exists", "trailing-whitespace",
                          lambda: enoent.diagnose(2, "data.txt\n")))
        cases.append(case("newline_inside", "trailing-whitespace",
                          lambda: enoent.diagnose(2, "da\nta.txt")))
        cases.append(case("trailing_slash", "missing-file",
                          lambda: enoent.diagnose(2, "nodir/")))
        cases.append(case("nested_missing_parent", "missing-parent",
                          lambda: enoent.diagnose(2, "a/b/c.txt")))
        cases.append(case("absolute_missing_parent", "missing-parent",
                          lambda: enoent.diagnose(2, str(base / "no" / "such" / "file.txt"))))
        cases.append(case("subprocess_bare_program", "missing-program",
                          lambda: enoent.diagnose(2, "nosuchprog", call="subprocess")))
        cases.append(case("subprocess_string_unknown", "argv-string-command",
                          lambda: enoent.diagnose(2, "nosuchprog -x", call="subprocess")))
        cases.append(case("subprocess_relative_with_space", "missing-file",
                          lambda: enoent.diagnose(2, "./my script.sh", call="subprocess")))
        cases.append(case("chdir_missing", "missing-cwd",
                          lambda: enoent.diagnose(2, "nodir", call="chdir")))
        cases.append(case("subprocess_cwd_missing", "missing-cwd",
                          lambda: enoent.diagnose(2, "nodir", call="subprocess", cwd="nodir")))
    finally:
        os.chdir(old_cwd)
        if old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = old_home
        shutil.rmtree(base, ignore_errors=True)

    for row in cases:
        row["detail"] = clean(row["detail"])
        row["suggestion"] = clean(row["suggestion"])
    summary = {"cases": len(cases), "ok": sum(1 for row in cases if row["ok"]),
               "distinct_kinds": len({row["kind"] for row in cases}),
               "runs_each": 1}
    record = {"meta": {"python": platform.python_version(), "uid": os.getuid(),
                       "euid": os.geteuid(), "host": platform.platform(), **summary},
              "cases": {row["case"]: row for row in cases}, "order": [r["case"] for r in cases],
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for row in cases:
        print(f"{row['case']:28} expected={row['expected']:22} got={row['kind']:22} "
              f"ok={row['ok']} lexists={row['lexists']} | {row['detail'][:70]}")
    if summary["ok"] != summary["cases"]:
        raise SystemExit("an edge case did not get its expected verdict")


if __name__ == "__main__":
    main()
