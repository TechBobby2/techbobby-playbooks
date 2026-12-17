#!/usr/bin/env python3
"""Where the interpreter takes its encoding from: the locale, the two variables, the flag.

Each case is a child process started with an environment built from nothing, so what it reports is
the interpreter's own decision and not this shell's. The child writes its report to a file as
ASCII, because its stdout is the thing being tested.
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

CASES = {
    "bare": {},
    "lang_c": {"LANG": "C"},
    "lang_c_coerce_only": {"LANG": "C", "PYTHONUTF8": "0"},
    "lang_c_both_explicit": {"LANG": "C", "PYTHONUTF8": "1", "PYTHONCOERCECLOCALE": "1"},
    "lang_c_no_coerce": {"LANG": "C", "PYTHONCOERCECLOCALE": "0"},
    "lc_all_c_no_coerce": {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"},
    "lang_c_utf8": {"LANG": "C.UTF-8"},
    "lang_c_utf8_io_ascii": {"LANG": "C.UTF-8", "PYTHONIOENCODING": "ascii"},
    "lang_c_no_coerce_no_utf8": {"LANG": "C", "PYTHONCOERCECLOCALE": "0",
                                 "PYTHONUTF8": "0"},
    "lc_all_c_no_coerce_no_utf8": {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0",
                                    "PYTHONUTF8": "0"},
    "ascii_io_with_replace": {"LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0",
                              "PYTHONIOENCODING": "ascii:replace"},
    "lang_c_no_coerce_io_utf8": {"LANG": "C", "PYTHONCOERCECLOCALE": "0",
                                 "PYTHONIOENCODING": "utf-8"},
    "lang_c_no_coerce_utf8_mode": {"LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "1"},
}
FLAG_CASE = ("lang_c_no_coerce_dash_x", {"LANG": "C", "PYTHONCOERCECLOCALE": "0"},
             ["-X", "utf8"])

# A process started by a process: the parent is coerced, and the question is what its child sees.
PARENT = r'''
import json, locale, os, subprocess, sys
report = {"parent_ctype_env": os.environ.get("LC_CTYPE"),
          "parent_getencoding": locale.getencoding()}
child_report = os.environ["CHILD_REPORT"] + ".nested"
env = dict(os.environ)
env["CHILD_REPORT"] = child_report
saved = os.environ["CHILD_REPORT"]
done = subprocess.run([sys.executable, "-c", os.environ["CHILD_CODE"]], capture_output=True, env=env)
report["child_returncode"] = done.returncode
if done.returncode == 0:
    report["child"] = json.loads(open(child_report).read())
else:
    report["child"] = {"error": done.stderr.decode("utf-8", "replace")[-200:]}
with open(saved, "w") as out:
    json.dump(report, out, ensure_ascii=True)
'''

CHILD = r'''
import json, locale, os, sys
report = {
    "stdout_encoding": sys.stdout.encoding,
    "stdout_errors": sys.stdout.errors,
    "stderr_encoding": sys.stderr.encoding,
    "preferred": locale.getpreferredencoding(False),
    "getencoding": locale.getencoding(),
    "ctype_locale": locale.setlocale(locale.LC_CTYPE),
    "ctype_env": os.environ.get("LC_CTYPE"),
    "utf8_mode": sys.flags.utf8_mode,
    "lang": os.environ.get("LANG"),
    "lc_all": os.environ.get("LC_ALL"),
    "coerce": os.environ.get("PYTHONCOERCECLOCALE"),
    "io_encoding": os.environ.get("PYTHONIOENCODING"),
    "pythonutf8": os.environ.get("PYTHONUTF8"),
    "xoptions": sys._xoptions.get("utf8"),
}
try:
    sys.stdout.write("\ud55c\uae00\n")
    sys.stdout.flush()
    report["print"] = "ok"
except UnicodeEncodeError as exc:
    report["print"] = "%s: %s %s" % (type(exc).__name__, exc.encoding, exc.reason)
path = os.environ["CHILD_REPORT"] + ".txt"
try:
    with open(path, "w") as handle:
        handle.write("\ud55c\uae00")
        report["file_encoding"] = handle.encoding
    report["file"] = "ok"
except UnicodeEncodeError as exc:
    report["file"] = "%s: %s %s" % (type(exc).__name__, exc.encoding, exc.reason)
    report["file_encoding"] = None
try:
    report["open_default"] = open(path, "w").encoding
except Exception as exc:
    report["open_default"] = type(exc).__name__
with open(os.environ["CHILD_REPORT"], "w") as out:
    json.dump(report, out, ensure_ascii=True)
'''


def one(name: str, extra: dict, args: list[str] | None = None,
        nested: bool = False) -> dict:
    runs = []
    for _ in range(RUNS):
        handle, report_path = tempfile.mkstemp(prefix="child-")
        pathlib.Path(report_path).unlink()
        base = {"PATH": "/usr/local/bin:/usr/bin:/bin", "CHILD_REPORT": report_path}
        base.update(extra)
        try:
            if nested:
                base["CHILD_CODE"] = CHILD
                result = textprobe.run(PARENT, env=base)
                outer = json.loads(pathlib.Path(report_path).read_text())
                inner = outer.pop("child")
                report = dict(inner)
                report["parent_ctype_env"] = outer["parent_ctype_env"]
                report["parent_getencoding"] = outer["parent_getencoding"]
            else:
                result = textprobe.run(CHILD, env=base, args=args)
                report = json.loads(pathlib.Path(report_path).read_text())
        finally:
            for suffix in ("", ".txt", ".nested", ".nested.txt"):
                try:
                    pathlib.Path(report_path + suffix).unlink()
                except FileNotFoundError:
                    pass
        report["returncode"] = result["returncode"]
        report["stdout_bytes"] = result["stdout_bytes"]
        report["stdout_hex"] = result["stdout"].encode("utf-8", "surrogateescape").hex()
        report["stderr_first"] = result["stderr_first"]
        runs.append(report)
    first = runs[0]
    keys = ("stdout_encoding", "print", "file", "utf8_mode", "ctype_locale", "ctype_env",
            "getencoding", "preferred")
    same = all({k: run[k] for k in keys} == {k: first[k] for k in keys} for run in runs)
    row = dict(first)
    row["case"] = name
    row["runs_identical"] = same
    return row


def main() -> None:
    rows = [one(name, extra) for name, extra in CASES.items()]
    name, extra, args = FLAG_CASE
    rows.append(one(name, extra, args))
    rows.append(one("child_of_coerced", {"LANG": "C"}, nested=True))
    rows.append(one("child_of_utf8_mode", {"LANG": "C", "PYTHONCOERCECLOCALE": "0"},
                    nested=True))
    record = {"runs_each": RUNS, "cases": rows,
              "consistent": all(row["runs_identical"] for row in rows)}
    for row in rows:
        print(f"{row['case']:28} stdout={str(row['stdout_encoding']):10} "
              f"preferred={str(row['preferred']):10} utf8_mode={row['utf8_mode']} "
              f"ctype={str(row['ctype_locale']):12} env={row['ctype_env']} "
              f"print={row['print']:38} file={row['file']}")
    textprobe.write("06_stdout.json", record)


if __name__ == "__main__":
    main()
