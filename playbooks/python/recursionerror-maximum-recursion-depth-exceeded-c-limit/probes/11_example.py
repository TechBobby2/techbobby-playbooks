"""Record the recurguard.py outputs the article shows.

    python3 probes/11_example.py    # writes results/11_example.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

from common import last_json, run_py, save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
SANDBOX_STR = str(SANDBOX)

EXPLAIN_WRAP = """import json, sys
sys.path.insert(0, {sandbox!r})
import recurguard
def show(exc):
    print(json.dumps({{"line": recurguard.explain(exc), "cause": recurguard.classify(exc),
                      "failure_depth": recurguard.failure_depth(exc)}}))
{body}
"""

PYTHON_BODY = """def probe(n=0):
    return probe(n + 1)
try:
    probe()
except RecursionError as exc:
    show(exc)
"""

REPR_BODY = """a = []
for _ in range(9997):
    a = [a]
try:
    repr(a)
except RecursionError as exc:
    show(exc)
"""

JSON_BODY = """s = "[" * 9998 + "]" * 9998
try:
    json.loads(s)
except RecursionError as exc:
    show(exc)
"""

NO_SUFFIX_BODY = """sys.setrecursionlimit(1000000)
class A:
    def __lt__(self, other):
        return self < other
try:
    A() < A()
except RecursionError as exc:
    show(exc)
"""

TOO_LOW_BODY = """try:
    sys.setrecursionlimit(1)
except RecursionError as exc:
    show(exc)
"""

MISC_CODE = """import json, sys
sys.path.insert(0, {sandbox!r})
import recurguard
out = {{}}
out["not_recursion"] = recurguard.classify(ValueError("x"))
out["effect_512k"] = recurguard.limit_effect(100000, 524288)
out["effect_2m"] = recurguard.limit_effect(100000, 2097152)
print(json.dumps(out))
"""


def explain_for(body: str) -> dict:
    result = run_py(EXPLAIN_WRAP.format(sandbox=SANDBOX_STR, body=body))
    return last_json(result["stdout"]) or {}


def main() -> None:
    plain = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py")],
                           capture_output=True, text=True, cwd=SANDBOX)
    json_run = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py"), "--json"],
                              capture_output=True, text=True, cwd=SANDBOX)
    data = last_json(json_run.stdout) or {}

    explains = {
        "python": explain_for(PYTHON_BODY),
        "repr": explain_for(REPR_BODY),
        "json": explain_for(JSON_BODY),
        "no_suffix": explain_for(NO_SUFFIX_BODY),
        "too_low": explain_for(TOO_LOW_BODY),
    }
    misc = last_json(run_py(MISC_CODE.format(sandbox=SANDBOX_STR))["stdout"]) or {}

    # Near the limit: headroom below 50 makes the CLI exit 1.
    low_code = (f"import sys; sys.path.insert(0, {SANDBOX_STR!r}); import recurguard; "
                "sys.setrecursionlimit(50); raise SystemExit(recurguard.main([]))")
    low = run_py(low_code)
    low_json = run_py(low_code.replace("recurguard.main([])", "recurguard.main(['--json'])"))

    record = {
        "plain": plain.stdout.strip(),
        "plain_exit": plain.returncode,
        "json_line": json_run.stdout.strip(),
        "json_exit": json_run.returncode,
        "json_report": data,
        "explain_python": explains["python"].get("line", ""),
        "explain_repr": explains["repr"].get("line", ""),
        "explain_json": explains["json"].get("line", ""),
        "explain_no_suffix": explains["no_suffix"].get("line", ""),
        "explain_too_low": explains["too_low"].get("line", ""),
        "explain_details": {key: {field: value for field, value in detail.items()
                                  if field != "line"}
                            for key, detail in explains.items()},
        "classify_not_recursion": misc.get("not_recursion", ""),
        "limit_effect_512k": misc.get("effect_512k"),
        "limit_effect_2m": misc.get("effect_2m"),
        "low_headroom_exit": low["returncode"],
        "low_headroom_stdout": low["stdout"],
        "low_headroom_json": last_json(low_json["stdout"]) or {},
    }
    save("11_example.json", record)
    print(json.dumps(record, ensure_ascii=False, indent=1)[:2600])


if __name__ == "__main__":
    main()
