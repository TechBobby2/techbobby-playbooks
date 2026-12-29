#!/usr/bin/env python3
"""Two threads importing a and b at once behind a barrier, five fresh runs."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_threads.json"
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))

import importcycle  # noqa: E402

RUNS = 5
BARRIER_TIMEOUT = 10

FILES = {
    "sync.py": ("from threading import Barrier\n"
                f"BARRIER = Barrier(2, timeout={BARRIER_TIMEOUT})\n"),
    "a.py": ("from sync import BARRIER\n"
             "BARRIER.wait()\n"
             "from b import B\n\n\n"
             "def A():\n"
             "    return 'A'\n"),
    "b.py": ("from sync import BARRIER\n"
             "BARRIER.wait()\n"
             "from a import A\n\n\n"
             "def B():\n"
             "    return 'B'\n"),
    "main.py": (
        "import importlib\n"
        "import json\n"
        "import threading\n\n"
        "out = {}\n\n"
        "def run(name):\n"
        "    try:\n"
        "        importlib.import_module(name)\n"
        "        out[name] = {'class': 'ok', 'message': ''}\n"
        "    except BaseException as exc:\n"
        "        out[name] = {'class': type(exc).__name__, 'message': str(exc)}\n\n"
        "threads = [threading.Thread(target=run, args=(name,)) for name in ('a', 'b')]\n"
        "for thread in threads:\n"
        "    thread.start()\n"
        "for thread in threads:\n"
        "    thread.join()\n"
        "print(json.dumps(out, sort_keys=True))\n"
    ),
}


def main() -> None:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    runs = []
    for number in range(1, RUNS + 1):
        with tempfile.TemporaryDirectory(prefix="ic99-threads-") as tmp:
            folder = pathlib.Path(tmp)
            for rel, content in FILES.items():
                (folder / rel).write_text(content, encoding="utf-8")
            done = subprocess.run([sys.executable, "main.py"], cwd=folder,
                                  capture_output=True, text=True, timeout=60, env=env)
            raw = done.stdout.strip()
            payload = json.loads(raw) if raw else {}
            record = {"run": number, "returncode": done.returncode,
                      "timed_out": False, "threads": {}}
            for name in ("a", "b"):
                entry = payload.get(name, {"class": "", "message": ""})
                message = entry["message"]
                line = f"{entry['class']}: {message}" if message else entry["class"]
                partial = "partially initialized module" in message
                try:
                    kind = importcycle.parse_error(line)["kind"]
                except ValueError:
                    kind = "unknown"
                record["threads"][name] = {
                    "class": entry["class"], "message": message,
                    "line": line, "partial": partial, "kind": kind,
                    "hint": "most likely due to a circular import" in message,
                }
            if "BrokenBarrierError" in raw or done.returncode != 0:
                record["timed_out"] = True
            runs.append(record)
            print(f"run {number}: rc={done.returncode} "
                  f"a={record['threads']['a']['class']} partial={record['threads']['a']['partial']} "
                  f"b={record['threads']['b']['class']} partial={record['threads']['b']['partial']}")
    summary = {
        "runs": len(runs),
        "both_import_error": sum(
            1 for row in runs
            if all(row["threads"][name]["class"] == "ImportError" for name in ("a", "b"))),
        "exactly_one_hinted": sum(
            1 for row in runs
            if sum(bool(row["threads"][name]["hint"]) for name in ("a", "b")) == 1),
        "hint_on_a": sum(1 for row in runs if row["threads"]["a"]["hint"]),
        "hint_on_b": sum(1 for row in runs if row["threads"]["b"]["hint"]),
        "timeouts": sum(1 for row in runs if row["timed_out"]),
    }
    record = {"meta": {"runs_each": RUNS, "python": sys.version.split()[0],
                       "threads": 2, "barrier_timeout_s": BARRIER_TIMEOUT},
              "summary": summary, "runs": runs}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("summary:", json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
