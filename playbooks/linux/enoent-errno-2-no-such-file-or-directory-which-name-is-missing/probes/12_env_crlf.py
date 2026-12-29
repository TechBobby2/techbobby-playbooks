#!/usr/bin/env python3
"""#!/usr/bin/env python3 saved with CRLF: no exception, exit code 127, env's stderr.

Five fresh child interpreters, each in a fresh temporary folder, write two scripts with
the shebang the article recommends: one saved with CRLF line endings and one LF control.
The child runs each as a program, records returncode, stdout, stderr lines and whether a
Python exception was raised, then asks enoent.diagnose() about the CRLF script.
The child runs with LC_ALL=C so the C library's quoting is the straight-quote form.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "results", "12_env_crlf.json")
RUNS = 5

CHILD = r"""
import json, os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import enoent

CRLF = b"#!/usr/bin/env python3\r\nprint(\"hi\")\n"
LF = b"#!/usr/bin/env python3\nprint(\"hi\")\n"
out = {}
for label, body in (("crlf", CRLF), ("lf", LF)):
    name = f"./env_{label}.py"
    with open(name, "wb") as handle:
        handle.write(body)
    os.chmod(name, 0o755)
    raised = None
    try:
        done = subprocess.run([name], capture_output=True, text=True, timeout=30)
    except OSError as exc:
        raised = type(exc).__name__
        out[label] = {"raised": raised, "errno": exc.errno}
        continue
    lines = [line for line in done.stderr.splitlines() if line.strip()]
    out[label] = {"raised": None, "returncode": done.returncode,
                  "stdout": done.stdout, "stderr_lines": lines,
                  "stderr_first": lines[0] if lines else ""}
out["crlf"]["shebang_token"] = enoent._read_shebang("env_crlf.py")
out["crlf"]["shebang_line_repr"] = repr(enoent._shebang_line("env_crlf.py"))
verdict = enoent.diagnose(2, "./env_crlf.py", call="subprocess")
out["crlf"]["verdict"] = verdict["kind"]
out["crlf"]["detail"] = verdict["detail"]
out["crlf"]["suggestion"] = verdict["suggestion"]
out["lf"]["shebang_token"] = enoent._read_shebang("env_lf.py")
print(json.dumps(out, ensure_ascii=False))
"""


def run_once() -> dict:
    folder = tempfile.mkdtemp(prefix="enoent-envcrlf-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["LC_ALL"] = "C"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, "-c", CHILD, os.path.join(ROOT, "sandbox")],
                              cwd=folder, capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"child exited {done.returncode}: {done.stderr[-300:]}")
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    env_version = subprocess.run(["/usr/bin/env", "--version"], capture_output=True,
                                 text=True, timeout=30).stdout.splitlines()[0]
    summary = {
        "runs": RUNS,
        "identical": sum(1 for key in keys if key == keys[0]),
        "crlf_raised": first["crlf"].get("raised"),
        "crlf_returncode": first["crlf"].get("returncode"),
        "crlf_stderr_first": first["crlf"].get("stderr_first"),
        "crlf_stderr_lines": first["crlf"].get("stderr_lines"),
        "crlf_shebang_token": first["crlf"].get("shebang_token"),
        "crlf_verdict": first["crlf"].get("verdict"),
        "lf_returncode": first["lf"].get("returncode"),
        "lf_stdout": first["lf"].get("stdout"),
        "lf_shebang_token": first["lf"].get("shebang_token"),
    }
    record = {"meta": {"python": platform.python_version(), "runs_each": RUNS,
                       "locale": "C (LC_ALL=C)", "env_version": env_version,
                       "uid": os.getuid(), "euid": os.geteuid()},
              "first": first, "runs": runs, "summary": summary}
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(record["meta"], indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(first, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
