"""Cost of executor submit, the gate, classification and state reads: 7 cells x 5 sessions x 9 rounds.

    python3 probes/12_timing.py    # writes results/12_timing.json
"""
from __future__ import annotations

import statistics
import subprocess
import sys

from common import ROOT, last_json, save

SANDBOX = ROOT / "sandbox"
CHILD = """import concurrent.futures as cf, json, statistics, sys, time
sys.path.insert(0, r'SANDBOX')
import executorshield

ROUNDS = 9
out = {}

def bench(name, fn, n):
    samples = []
    for _ in range(ROUNDS):
        start = time.perf_counter_ns()
        for _ in range(n):
            fn()
        elapsed = time.perf_counter_ns() - start
        samples.append(elapsed / n / 1000.0)
    out[name] = {'samples': samples, 'median': statistics.median(samples)}

plain = cf.ThreadPoolExecutor(max_workers=1)
plain.submit(lambda: 0).result()
bench('raw_submit_result', lambda: plain.submit(lambda: 1).result(), 100)

gate = executorshield.SubmitGate(max_workers=1)
gate.submit(lambda: 0).result()
bench('gate_submit_result', lambda: gate.submit(lambda: 1).result(), 100)
gate.close()

closed_gate = executorshield.SubmitGate(max_workers=1)
closed_gate.close()
bench('gate_rejected', lambda: closed_gate.submit(lambda: 1), 500)

plain.shutdown()
bench('safe_submit_closed', lambda: executorshield.safe_submit(plain, lambda: 1), 200)

message = RuntimeError('cannot schedule new futures after interpreter shutdown')
bench('classify_message', lambda: executorshield.classify(message), 500)

state_pool = cf.ThreadPoolExecutor(max_workers=1)
state_pool.submit(lambda: 0).result()
bench('executor_state', lambda: executorshield.executor_state(state_pool), 500)
state_pool.shutdown(wait=True)

def roundtrip():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    pool.submit(lambda: 1).result()
    pool.shutdown()
bench('new_pool_roundtrip', roundtrip, 30)
print(json.dumps(out))
"""


def main() -> None:
    code = CHILD.replace("SANDBOX", str(SANDBOX))
    sessions = []
    for _ in range(5):
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              timeout=120)
        if proc.returncode != 0:
            raise SystemExit(proc.stderr[-800:])
        sessions.append(last_json(proc.stdout))
    names = list(sessions[0])
    cells = {}
    for name in names:
        all_samples = [value for session in sessions for value in session[name]["samples"]]
        medians = [session[name]["median"] for session in sessions]
        cells[name] = {
            "median_us": round(statistics.median(all_samples), 3),
            "min_us": round(min(all_samples), 3),
            "max_us": round(max(all_samples), 3),
            "session_low_us": round(min(medians), 3),
            "session_high_us": round(max(medians), 3),
            "samples": len(all_samples),
        }
    payload = {"meta": {"cells": len(cells), "sessions": 5, "rounds_each": 9,
                        "runs_total": len(cells) * 5 * 9}, "cells": cells}
    save("12_timing.json", payload)
    for name, cell in cells.items():
        print(f"{name:26} median={cell['median_us']:10.3f} us  "
              f"min={cell['min_us']:.3f} max={cell['max_us']:.3f}  "
              f"session {cell['session_low_us']:.3f}-{cell['session_high_us']:.3f}")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
