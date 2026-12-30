#!/usr/bin/env python3
"""Quick fix: Before, After and the two one-call variants, run directly and imported,
under three TZ values, five fresh child interpreters each."""
from __future__ import annotations

import difflib
import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_quickfix.json"
SANDBOX = ROOT / "sandbox"
RUNS = 5
CHANGED_LINE = 8
TZS = ["UTC", "Asia/Seoul", "America/New_York"]
LAYOUTS = {
    "before": "    now = datetime.datetime.utcnow()",
    "after": "    now = datetime.datetime.now(datetime.timezone.utc)",
    "replace": "    now = datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc)",
    "astimezone": "    now = datetime.datetime.utcnow().astimezone(datetime.timezone.utc)",
}
SHIFT = ("from datetime import datetime, timezone; "
         "n = datetime.utcnow(); "
         "print(round((n.astimezone(timezone.utc) - n.replace(tzinfo=timezone.utc))"
         ".total_seconds()))")


def env_for(tz: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = tz
    return env


def summarize(done: subprocess.CompletedProcess) -> dict:
    stderr_lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    return {"returncode": done.returncode, "stdout": done.stdout.strip(),
            "stderr_last": stderr_lines[-1] if stderr_lines else "",
            "deprecation_warnings": sum(1 for line in stderr_lines
                                        if "DeprecationWarning" in line)}


def run_five(argv: list[str], cwd: pathlib.Path, tz: str) -> dict:
    runs = []
    for _ in range(RUNS):
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                              env=env_for(tz), cwd=str(cwd))
        runs.append(summarize(done))
    keys = [json.dumps(row, sort_keys=True) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    return first


def main() -> None:
    before_path = SANDBOX / "snippet_before.py"
    after_path = SANDBOX / "snippet_after.py"
    before_text = before_path.read_text(encoding="utf-8").splitlines()
    after_text = after_path.read_text(encoding="utf-8").splitlines()
    diff = [line for line in difflib.unified_diff(before_text, after_text, lineterm="", n=0)
            if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]
    changed = [index + 1 for index, (a, b) in enumerate(zip(before_text, after_text)) if a != b]

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="quickfix-"))
    try:
        paths = {"before": before_path, "after": after_path}
        for name in ("replace", "astimezone"):
            text = list(before_text)
            text[CHANGED_LINE - 1] = LAYOUTS[name]
            target = tmp / f"snippet_{name}.py"
            target.write_text("\n".join(text) + "\n", encoding="utf-8")
            paths[name] = target

        direct: dict[str, dict] = {}
        imported: dict[str, dict] = {}
        for tz in TZS:
            direct[tz] = {}
            imported[tz] = {}
            for name in LAYOUTS:
                path = paths[name]
                direct[tz][name] = run_five([sys.executable, str(path)], path.parent, tz)
                import_line = f"import {path.stem} as m; print('expired:', m.is_expired())"
                imported[tz][name] = run_five([sys.executable, "-c", import_line], path.parent, tz)

        shift = {}
        for tz in TZS:
            runs = []
            for _ in range(RUNS):
                done = subprocess.run([sys.executable, "-c", SHIFT], capture_output=True,
                                      text=True, timeout=60, env=env_for(tz))
                if done.returncode != 0:
                    raise RuntimeError(done.stderr[-300:])
                runs.append(int(done.stdout.strip()))
            shift[tz] = {"diff_s": runs[0], "identical_runs": runs.count(runs[0])}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    utc = direct["UTC"]
    cells = [(tz, name) for tz in TZS for name in LAYOUTS]
    summary = {
        "runs_each": RUNS,
        "layouts": len(LAYOUTS),
        "timezones": len(TZS),
        "direct_runs": len(cells) * RUNS,
        "import_runs": len(cells) * RUNS,
        "shift_runs": len(TZS) * RUNS,
        "before_rc": utc["before"]["returncode"],
        "after_rc": utc["after"]["returncode"],
        "replace_rc": utc["replace"]["returncode"],
        "astimezone_rc": utc["astimezone"]["returncode"],
        "before_identical": utc["before"]["identical_runs"],
        "after_identical": utc["after"]["identical_runs"],
        "replace_identical": utc["replace"]["identical_runs"],
        "astimezone_identical": utc["astimezone"]["identical_runs"],
        "before_warnings": utc["before"]["deprecation_warnings"],
        "after_warnings": utc["after"]["deprecation_warnings"],
        "replace_warnings": utc["replace"]["deprecation_warnings"],
        "astimezone_warnings": utc["astimezone"]["deprecation_warnings"],
        "before_stdout": utc["before"]["stdout"],
        "before_stderr_last": utc["before"]["stderr_last"],
        "after_stdout": utc["after"]["stdout"],
        "replace_stdout": utc["replace"]["stdout"],
        "astimezone_stdout": utc["astimezone"]["stdout"],
        "direct_identical_all": sum(1 for tz, name in cells
                                    if direct[tz][name]["identical_runs"] == RUNS),
        "import_identical_all": sum(1 for tz, name in cells
                                    if imported[tz][name]["identical_runs"] == RUNS),
        "import_before_rc": imported["UTC"]["before"]["returncode"],
        "import_before_stderr_last": imported["UTC"]["before"]["stderr_last"],
        "import_after_rc": imported["UTC"]["after"]["returncode"],
        "import_after_stdout": imported["UTC"]["after"]["stdout"],
        "import_replace_rc": imported["UTC"]["replace"]["returncode"],
        "import_astimezone_rc": imported["UTC"]["astimezone"]["returncode"],
        "shift_utc": shift["UTC"]["diff_s"],
        "shift_seoul": shift["Asia/Seoul"]["diff_s"],
        "shift_newyork": shift["America/New_York"]["diff_s"],
        "shift_identical_all": sum(1 for tz in TZS if shift[tz]["identical_runs"] == RUNS),
    }
    summary["total_runs"] = summary["direct_runs"] + summary["import_runs"] + summary["shift_runs"]
    record = {
        "meta": {"runs_each": RUNS, "python": platform.python_version(),
                 "timezones": TZS, "layouts": LAYOUTS, "total_lines": len(before_text),
                 "changed_lines": changed, "diff": diff, "before": before_text,
                 "after": after_text},
        "direct": direct, "imported": imported, "shift": shift, "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("changed lines:", changed, diff)
    for tz in TZS:
        for name in LAYOUTS:
            row = direct[tz][name]
            imp = imported[tz][name]
            print(f"{tz:16} {name:10} direct rc={row['returncode']} {row['stdout']!r} "
                  f"{row['stderr_last'][:48]!r} {row['identical_runs']}/{RUNS} | "
                  f"import rc={imp['returncode']} {imp['stdout']!r} "
                  f"{imp['stderr_last'][:48]!r} {imp['identical_runs']}/{RUNS}")
    print("shift (astimezone - replace, s):", {tz: shift[tz]["diff_s"] for tz in TZS})


if __name__ == "__main__":
    main()
