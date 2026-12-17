#!/usr/bin/env python3
"""The flag that finds an open() with no encoding: -X warn_default_encoding (PEP 597).

Each case is a child interpreter started with an environment built from nothing. The child calls
open() four ways and records, for each call, the encoding it picked and every warning that was
raised. One case keeps the interpreter's own warning filters, so -W error::EncodingWarning turns
the warning into the exception a CI job would see.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import textprobe  # noqa: E402

RUNS = 5

CHILD = r'''
import io, json, locale, os, sys, warnings

mode = os.environ.get("CHILD_MODE", "record")
path = os.environ["CHILD_REPORT"] + ".txt"
report = {"warn_flag": sys.flags.warn_default_encoding,
          "dev_mode": sys.flags.dev_mode,
          "env_var": os.environ.get("PYTHONWARNDEFAULTENCODING"),
          "xoptions": {key: str(value) for key, value in sys._xoptions.items()},
          "warnings_filters": len(warnings.filters)}


def attempt(label, function):
    with warnings.catch_warnings(record=True) as caught:
        if mode == "record":
            warnings.simplefilter("always")
        try:
            value = function()
            outcome = {"ok": True, "value": value}
        except Exception as exc:
            outcome = {"ok": False, "error": type(exc).__name__, "message": str(exc)[:200]}
    outcome["warnings"] = [item.category.__name__ + ": " + str(item.message)[:160]
                           for item in caught]
    report[label] = outcome


def open_text():
    with open(path, "w") as handle:
        handle.write("ok")
        return handle.encoding


def open_explicit():
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("ok")
        return handle.encoding


def open_binary():
    with open(path, "rb") as handle:
        return handle.mode


def text_wrapper():
    with open(path, "rb") as raw:
        wrapper = io.TextIOWrapper(raw)
        encoding = wrapper.encoding
        wrapper.detach()
        return encoding


attempt("open_text", open_text)
attempt("open_explicit", open_explicit)
attempt("open_binary", open_binary)
attempt("text_wrapper", text_wrapper)
attempt("preferred", locale.getpreferredencoding)
attempt("preferred_quiet", lambda: locale.getpreferredencoding(False))
# The report is written by the child, so it has to name its own encoding: without one, this
# write is the first thing -W error::EncodingWarning refuses.
with open(os.environ["CHILD_REPORT"], "w", encoding="utf-8") as out:
    json.dump(report, out, ensure_ascii=True)
'''

# name -> (interpreter arguments, environment, how the child treats warning filters)
CASES = {
    "plain": ([], {}, "record"),
    "flag": (["-X", "warn_default_encoding"], {}, "record"),
    "env_var": ([], {"PYTHONWARNDEFAULTENCODING": "1"}, "record"),
    "flag_error": (["-X", "warn_default_encoding", "-W", "error::EncodingWarning"], {}, "asis"),
    "dev_mode": (["-X", "dev"], {}, "record"),
    "flag_ascii_locale": (["-X", "warn_default_encoding"],
                          {"LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}, "record"),
}

LABELS = {
    "plain": "nothing set",
    "flag": "-X warn_default_encoding",
    "env_var": "PYTHONWARNDEFAULTENCODING=1",
    "flag_error": "-X warn_default_encoding, -W error::EncodingWarning",
    "dev_mode": "-X dev",
    "flag_ascii_locale": "LANG=C, coercion 0, PYTHONUTF8=0, -X warn_default_encoding",
}

ACTIONS = ("open_text", "open_explicit", "open_binary", "text_wrapper", "preferred",
           "preferred_quiet")
KEYS = ("warn_flag", "dev_mode", "env_var")


def one(name: str) -> dict:
    args, extra, mode = CASES[name]
    runs = []
    for _ in range(RUNS):
        report_path = tempfile.mktemp(prefix="warn-")
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "CHILD_REPORT": report_path,
               "CHILD_MODE": mode}
        env.update(extra)
        try:
            result = textprobe.run(CHILD, env=env, args=args)
            report = json.loads(pathlib.Path(report_path).read_text())
        finally:
            for suffix in ("", ".txt"):
                try:
                    pathlib.Path(report_path + suffix).unlink()
                except FileNotFoundError:
                    pass
        report["returncode"] = result["returncode"]
        report["stderr_first"] = result["stderr_first"]
        runs.append(report)
    first = runs[0]
    same = all({key: run[key] for key in KEYS} == {key: first[key] for key in KEYS}
               and {action: run[action] for action in ACTIONS}
               == {action: first[action] for action in ACTIONS} for run in runs)
    row = {key: first[key] for key in KEYS}
    row.update({action: first[action] for action in ACTIONS})
    row["case"] = name
    row["label"] = LABELS[name]
    row["args"] = args
    row["env"] = extra
    row["returncode"] = first["returncode"]
    row["stderr_first"] = first["stderr_first"]
    row["runs_identical"] = same
    return row


def outcome(cell: dict) -> str:
    """One cell of the article table: what the call did, in a word."""
    if not cell["ok"]:
        return "raises " + cell["error"]
    return "warns" if cell["warnings"] else "silent"


def main() -> None:
    rows = [one(name) for name in CASES]
    record = {"runs_each": RUNS, "chunk_case": "flag_ascii_locale", "cases": rows,
              "consistent": all(row["runs_identical"] for row in rows)}
    for row in rows:
        print(f"{row['case']:20} flag={row['warn_flag']} dev={str(row['dev_mode']):5} "
              f"default={str(row['open_text'].get('value')):16} "
              f"open={outcome(row['open_text']):28} explicit={outcome(row['open_explicit'])} "
              f"wrapper={outcome(row['text_wrapper'])}")
    textprobe.write("10_warn_encoding.json", record)
    print(f"{len(rows)} cases, {RUNS} runs each, consistent={record['consistent']}")


if __name__ == "__main__":
    main()
