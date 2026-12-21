"""Time bash's fork retry loop: when does each of its five stderr lines appear?

    python3 probes/04_bash_retry.py     # writes results/04_bash_retry.json

bash sets its own RLIMIT_NPROC with `ulimit -u` to a value equal to the threads the uid
already owns once bash is running, then tries to fork /bin/true. The stderr lines are read
one at a time with a timestamp so the gaps between retries are measured rather than guessed.
"""
from __future__ import annotations

import json
import os
import pathlib
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_bash_retry.json"
RUNS = 5


def uid_threads(uid: int | None = None) -> int:
    wanted = str(os.getuid() if uid is None else uid)
    total = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            text = pathlib.Path(f"/proc/{entry}/status").read_text()
        except OSError:
            continue
        real_uid, count = None, 0
        for line in text.splitlines():
            if line.startswith("Uid:"):
                real_uid = line.split()[1]
            elif line.startswith("Threads:"):
                count = int(line.split()[1])
        if real_uid == wanted:
            total += count
    return total


def one_run() -> dict:
    uid_now = uid_threads()
    limit = uid_now + 1
    command = f"ulimit -u {limit}; /bin/true; /bin/echo after"
    started = time.perf_counter()
    proc = subprocess.Popen(["bash", "-c", command], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    lines = []
    assert proc.stderr is not None
    for line in proc.stderr:
        lines.append({"t_ms": round((time.perf_counter() - started) * 1000.0, 1),
                      "line": line.rstrip("\n")})
    stdout = proc.stdout.read() if proc.stdout else ""
    returncode = proc.wait(timeout=60)
    total_ms = round((time.perf_counter() - started) * 1000.0, 1)
    gaps = [round(lines[i]["t_ms"] - lines[i - 1]["t_ms"], 1) for i in range(1, len(lines))]
    return {"uid_threads": uid_now, "limit": limit, "command": command,
            "lines": lines, "gaps_ms": gaps, "returncode": returncode,
            "stdout": stdout, "total_ms": total_ms}


def main() -> None:
    runs = [one_run() for _ in range(RUNS)]
    firsts = [run["lines"][0]["t_ms"] for run in runs if run["lines"]]
    totals = [run["total_ms"] for run in runs]
    gaps = [gap for run in runs for gap in run["gaps_ms"]]
    payload = {
        "runs": runs,
        "summary": {
            "runs": RUNS,
            "line_counts": sorted({len(run["lines"]) for run in runs}),
            "returncodes": sorted({run["returncode"] for run in runs}),
            "first_line_ms": {"median": statistics.median(firsts), "min": min(firsts),
                              "max": max(firsts)} if firsts else None,
            "total_ms": {"median": statistics.median(totals), "min": min(totals),
                         "max": max(totals)},
            "gaps_ms_median": [statistics.median(g) for g in zip(*[r["gaps_ms"] for r in runs])]
            if all(run["gaps_ms"] for run in runs) else [],
            "gaps_ms_all": gaps,
        },
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    print([line["line"] for line in runs[0]["lines"]])


if __name__ == "__main__":
    sys.exit(main())
