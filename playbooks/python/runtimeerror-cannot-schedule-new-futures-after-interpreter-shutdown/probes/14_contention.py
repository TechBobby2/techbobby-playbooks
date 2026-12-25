"""SubmitGate under contention: raw submit() against SubmitGate.submit() at 1, 4 and 8 threads.

Each round starts the caller threads on a barrier, submits CALLS trivial jobs per thread with
submit() only (no result() wait), records the submit-call latency and the submit throughput,
then waits for every future before the next round. Two warm-up rounds precede the recorded
rounds. Writes results/14_contention.json.

    python3 probes/14_contention.py
"""
from __future__ import annotations

import statistics
import subprocess
import sys

from common import ROOT, last_json, save

SANDBOX = ROOT / "sandbox"
THREADS = (1, 4, 8)
SESSIONS = 5
ROUNDS = 9
CALLS = 200
WORKERS = 4

CHILD = """import concurrent.futures as cf, json, statistics, sys, threading, time
sys.path.insert(0, r'SANDBOX')
import executorshield

ROUNDS = 9
CALLS = 200
WORKERS = 4
THREADS = (1, 4, 8)
out = {}

def one_round(submit_fn, n_threads, barrier):
    lat = [[] for _ in range(n_threads)]
    futures = [[] for _ in range(n_threads)]
    def worker(idx):
        samples = lat[idx]
        kept = futures[idx]
        barrier.wait()
        for _ in range(CALLS):
            start = time.perf_counter_ns()
            kept.append(submit_fn())
            samples.append((time.perf_counter_ns() - start) / 1000.0)
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
    for thread in threads:
        thread.start()
    barrier.wait()
    started = time.perf_counter_ns()
    for thread in threads:
        thread.join()
    submitted_at = time.perf_counter_ns()
    for kept in futures:
        for future in kept:
            future.result()
    done_at = time.perf_counter_ns()
    total = n_threads * CALLS
    all_lat = [value for samples in lat for value in samples]
    return {
        'median_us': statistics.median(all_lat),
        'min_us': min(all_lat),
        'max_us': max(all_lat),
        'submit_calls_per_s': total / ((submitted_at - started) / 1e9),
        'done_calls_per_s': total / ((done_at - started) / 1e9),
    }

for kind in ('raw', 'gate'):
    for n_threads in THREADS:
        pool = cf.ThreadPoolExecutor(max_workers=WORKERS)
        target = pool if kind == 'raw' else executorshield.SubmitGate(pool)
        target.submit(lambda: 0).result()
        barrier = threading.Barrier(n_threads + 1)
        submit_fn = (lambda: target.submit(lambda: 0))
        for _ in range(2):
            one_round(submit_fn, n_threads, barrier)
        rounds = [one_round(submit_fn, n_threads, barrier) for _ in range(ROUNDS)]
        if kind == 'gate':
            target.close()
        else:
            pool.shutdown()
        out[f'{kind}_{n_threads}t'] = rounds
print(json.dumps(out))
"""


def main() -> None:
    code = CHILD.replace("SANDBOX", str(SANDBOX))
    sessions = []
    for _ in range(SESSIONS):
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              timeout=300)
        if proc.returncode != 0:
            raise SystemExit(proc.stderr[-1200:])
        sessions.append(last_json(proc.stdout))
    cells = {}
    for name in sessions[0]:
        kind, thread_part = name.split("_")
        rounds = [row for session in sessions for row in session[name]]
        per_session_medians = [statistics.median(row["median_us"] for row in session[name])
                               for session in sessions]
        submit_thr = [row["submit_calls_per_s"] for row in rounds]
        done_thr = [row["done_calls_per_s"] for row in rounds]
        cells[name] = {
            "kind": kind, "threads": int(thread_part.rstrip("t")), "worker_threads": WORKERS,
            "calls_per_thread": CALLS, "rounds": len(rounds),
            "samples_per_round": int(thread_part.rstrip("t")) * CALLS,
            "median_us": round(statistics.median(row["median_us"] for row in rounds), 3),
            "min_us": round(min(row["min_us"] for row in rounds), 3),
            "max_us": round(max(row["max_us"] for row in rounds), 3),
            "session_low_us": round(min(per_session_medians), 3),
            "session_high_us": round(max(per_session_medians), 3),
            "submit_calls_per_s": round(statistics.median(submit_thr)),
            "submit_low_per_s": round(min(submit_thr)),
            "submit_high_per_s": round(max(submit_thr)),
            "done_calls_per_s": round(statistics.median(done_thr)),
            "done_low_per_s": round(min(done_thr)),
            "done_high_per_s": round(max(done_thr)),
        }
    payload = {"meta": {"cells": len(cells), "threads": list(THREADS), "sessions": SESSIONS,
                        "rounds_each": ROUNDS, "calls_per_thread": CALLS,
                        "worker_threads": WORKERS, "warmup_rounds": 2,
                        "runs_total": len(cells) * SESSIONS * ROUNDS},
               "cells": cells}
    save("14_contention.json", payload)
    for name, cell in cells.items():
        print(f"{name:8} median={cell['median_us']:9.3f} us  min={cell['min_us']:.3f} "
              f"max={cell['max_us']:.3f}  session {cell['session_low_us']:.3f}-"
              f"{cell['session_high_us']:.3f}  submit {cell['submit_calls_per_s']:,}/s "
              f"done {cell['done_calls_per_s']:,}/s")
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
