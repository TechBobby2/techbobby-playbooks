"""Record the executorshield.py outputs and demo lines the article prints.

    python3 probes/10_guard_example.py    # writes results/10_guard.json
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

EXPLAIN_CODE = """import json, sys
sys.path.insert(0, {sandbox!r})
import executorshield
cases = {{
    'after_shutdown': RuntimeError('cannot schedule new futures after shutdown'),
    'after_interpreter': RuntimeError('cannot schedule new futures after interpreter shutdown'),
    'asyncio_shutdown': RuntimeError('Executor shutdown has been called'),
    'loop_closed': RuntimeError('Event loop is closed'),
    'broken_pool': RuntimeError('BrokenProcessPool: A child process terminated abruptly'),
    'atexit_import': RuntimeError("can't register atexit after shutdown"),
}}
out = {{key: executorshield.explain(exc) for key, exc in cases.items()}}
out['kinds'] = {{key: executorshield.classify(exc) for key, exc in cases.items()}}
out['not_executor'] = executorshield.classify(ValueError('x'))
print(json.dumps(out, ensure_ascii=False))
"""

DEMO_CODE = """import concurrent.futures as cf, json, sys, time
sys.path.insert(0, {sandbox!r})
import executorshield, quickfix

gate = executorshield.SubmitGate(max_workers=2)
futures = [gate.submit(lambda n=n: n, n) for n in range(1, 5)]
results = [future.result(timeout=2) for future in futures]
gate.close()
late = gate.submit(lambda: 99)
stats = gate.stats()
state = executorshield.executor_state(gate.executor)

plain = cf.ThreadPoolExecutor(max_workers=1)
plain.submit(lambda: 1).result()
plain.shutdown()
safe = executorshield.safe_submit(plain, lambda: 2)
quick = quickfix.submit_or_none(plain, lambda: 3)

with quickfix.guarded_executor(max_workers=1) as guard:
    accepted = guard.submit(lambda: 5).result(timeout=2)
    inner_stats = guard.stats()

timed = cf.ThreadPoolExecutor(max_workers=1)
timed.submit(time.sleep, 0.05)
joined = executorshield.join_executor(timed, timeout=1.0)

pp = cf.ProcessPoolExecutor(max_workers=1)
try:
    executorshield.join_executor(pp, timeout=1.0)
    join_process_error = 'no error'
except TypeError as exc:
    join_process_error = str(exc)
finally:
    pp.shutdown(wait=True)

print(json.dumps({{
    'gate_results': results, 'late_submit_is_none': late is None,
    'stats': stats, 'state': state,
    'safe_submitted': safe['submitted'], 'safe_reason': safe['reason'],
    'quickfix_late_is_none': quick is None,
    'guarded_result': accepted, 'guarded_stats': inner_stats,
    'joined': joined,
    'join_process_error': join_process_error,
}}, ensure_ascii=False))
"""

CLOSE_RACE_CODE = """import concurrent.futures as cf, json, statistics, sys, threading, time
sys.path.insert(0, {sandbox!r})
import executorshield

RUNS = 5
rounds = []
for _ in range(RUNS):
    gate = executorshield.SubmitGate(max_workers=1)
    started = threading.Event()
    outcome = {{}}
    late = []
    stop = threading.Event()

    def task():
        started.set()
        time.sleep(0.15)
        t0 = time.perf_counter_ns()
        result = gate.submit(lambda: 99)
        outcome['none'] = result is None
        outcome['ms'] = (time.perf_counter_ns() - t0) / 1e6

    def external():
        while not gate._closed:
            time.sleep(0.0005)
        while not stop.is_set():
            t0 = time.perf_counter_ns()
            result = gate.submit(lambda: 1)
            late.append(((time.perf_counter_ns() - t0) / 1000.0, result is None))
            time.sleep(0.001)

    gate.submit(task)
    started.wait(2)
    ext = threading.Thread(target=external)
    ext.start()
    t_close = time.perf_counter()
    gate.close(wait=True)
    close_ms = (time.perf_counter() - t_close) * 1000
    stop.set()
    ext.join()
    rounds.append({{
        'deadlock': False,
        'in_task_submit_is_none': outcome.get('none'),
        'in_task_submit_elapsed_ms': round(outcome.get('ms', -1), 3),
        'close_elapsed_ms': round(close_ms, 2),
        'late_submit_count': len(late),
        'late_submit_median_us': round(statistics.median([value for value, _ in late]), 3),
        'late_submit_max_us': round(max(value for value, _ in late), 3),
        'late_submit_all_none': all(ok for _, ok in late),
    }})
summary = {{
    'runs': RUNS,
    'all_in_task_submit_none': all(row['in_task_submit_is_none'] for row in rounds),
    'in_task_submit_elapsed_median_ms': round(statistics.median(
        row['in_task_submit_elapsed_ms'] for row in rounds), 3),
    'in_task_submit_elapsed_max_ms': round(max(
        row['in_task_submit_elapsed_ms'] for row in rounds), 3),
    'close_elapsed_median_ms': round(statistics.median(
        row['close_elapsed_ms'] for row in rounds), 2),
    'close_elapsed_min_ms': round(min(row['close_elapsed_ms'] for row in rounds), 2),
    'close_elapsed_max_ms': round(max(row['close_elapsed_ms'] for row in rounds), 2),
    'late_submit_count_median': round(statistics.median(
        row['late_submit_count'] for row in rounds)),
    'late_submit_median_us': round(statistics.median(
        row['late_submit_median_us'] for row in rounds), 3),
    'late_submit_max_us': round(max(row['late_submit_max_us'] for row in rounds), 3),
    'all_late_submit_none': all(row['late_submit_all_none'] for row in rounds),
    'rounds': rounds,
}}
print(json.dumps(summary, ensure_ascii=False))
"""


def main() -> None:
    plain = subprocess.run([sys.executable, str(SANDBOX / "executorshield.py")],
                           capture_output=True, text=True, cwd=SANDBOX)
    json_run = subprocess.run([sys.executable, str(SANDBOX / "executorshield.py"), "--json"],
                              capture_output=True, text=True, cwd=SANDBOX)
    message_run = subprocess.run(
        [sys.executable, str(SANDBOX / "executorshield.py"), "--message",
         "RuntimeError: cannot schedule new futures after interpreter shutdown"],
        capture_output=True, text=True, cwd=SANDBOX)
    explains = last_json(run_py(EXPLAIN_CODE.format(sandbox=SANDBOX_STR))["stdout"]) or {}
    demo = last_json(run_py(DEMO_CODE.format(sandbox=SANDBOX_STR), timeout=15)["stdout"]) or {}
    close_race = last_json(run_py(CLOSE_RACE_CODE.format(sandbox=SANDBOX_STR), timeout=30)["stdout"]) or {}
    record = {
        "plain": plain.stdout.strip(), "plain_exit": plain.returncode,
        "json_line": json_run.stdout.strip(), "json_exit": json_run.returncode,
        "json_report": last_json(json_run.stdout) or {},
        "message_output": message_run.stdout.strip(), "message_exit": message_run.returncode,
        "explains": explains,
        "demo": demo,
        "close_race": close_race,
    }
    save("10_guard.json", record)
    print(json.dumps(record, ensure_ascii=False, indent=1)[:3500])


if __name__ == "__main__":
    main()
