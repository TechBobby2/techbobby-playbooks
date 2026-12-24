"""RLIMIT_STACK and the default thread stack: under `ulimit -s 512` a plain Thread() inherits it.

    python3 probes/17_rlimit_thread.py    # writes results/17_rlimit_thread.json
"""
from __future__ import annotations

import json

from common import last_json, run_py, save

CODE = """import json, threading
print(json.dumps({{"thread_stack_setting": threading.stack_size()}}))
DEPTH = {depth}
def worker():
    a = []
    for _ in range(DEPTH):
        a = [a]
    print(json.dumps({{"length": len(repr(a))}}))
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""


def depth_run(depth: int, stack_kb: int | None) -> dict:
    result = run_py(CODE.format(depth=depth), stack_kb=stack_kb)
    data = last_json(result["stdout"]) or {}
    first = result["stdout"].splitlines()[0] if result["stdout"] else ""
    try:
        setting = json.loads(first).get("thread_stack_setting")
    except (ValueError, IndexError):
        setting = None
    if result["signal"]:
        outcome = "signal"
    elif "RecursionError" in result["stderr"]:
        outcome = "recursion-error"
    elif result["returncode"] == 0 and data.get("length") is not None:
        outcome = "ok"
    else:
        outcome = "other"
    return {
        "returncode": result["returncode"], "signal": result["signal"],
        "shell_code": result["shell_code"], "outcome": outcome, "length": data.get("length"),
        "thread_stack_setting": setting,
        "stderr_last": result["stderr"].splitlines()[-1] if result["stderr"] else "",
        "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
    }


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "length"},
                      sort_keys=True, ensure_ascii=False)


def repeated(fn, runs: int = 5) -> dict:
    samples = [fn() for _ in range(runs)]
    record = dict(samples[0])
    record["identical_runs"] = sum(1 for sample in samples
                                   if signature(sample) == signature(samples[0]))
    record["runs"] = runs
    return record


def find_boundary() -> tuple[int, int]:
    lo, hi = 1, 5000
    if depth_run(lo, 512)["outcome"] != "ok":
        raise SystemExit("ulimit 512 default thread: depth 1 not ok")
    if depth_run(hi, 512)["outcome"] == "ok":
        raise SystemExit("ulimit 512 default thread: still ok at 5000")
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if depth_run(mid, 512)["outcome"] == "ok":
            lo = mid
        else:
            hi = mid
    return lo, hi


def main() -> None:
    lo, hi = find_boundary()
    ok_runs = repeated(lambda: depth_run(lo, 512))
    crash_runs = repeated(lambda: depth_run(hi, 512))
    boundary = {
        "max_ok_depth": lo, "first_crash_depth": hi,
        "ok_outcome": ok_runs["outcome"], "crash_outcome": crash_runs["outcome"],
        "crash_signal": crash_runs["signal"], "crash_shell_code": crash_runs["shell_code"],
        "ok_identical_runs": ok_runs["identical_runs"],
        "crash_identical_runs": crash_runs["identical_runs"], "runs_each": 5,
    }
    print(f"ulimit 512 default thread: ok<={lo} crash>={hi} signal={boundary['crash_signal']} "
          f"identical {boundary['ok_identical_runs']}/5 {boundary['crash_identical_runs']}/5")

    singles = {
        "ulimit_512_default_thread_9997": {
            "depth": 9997, "stack_kb": 512,
            "record": repeated(lambda: depth_run(9997, 512))},
        "no_ulimit_default_thread_9997": {
            "depth": 9997, "stack_kb": None,
            "record": repeated(lambda: depth_run(9997, None))},
    }
    for key, cell in singles.items():
        record = cell["record"]
        print(f"{key:34} outcome={record['outcome']} signal={record['signal']} "
              f"rc={record['returncode']} setting={record['thread_stack_setting']} "
              f"identical={record['identical_runs']}/5 stderr_last={record['stderr_last'][:70]!r}")

    payload = {"meta": {"stack_kb": 512, "runs_each": 5,
                        "thread_stack_setting": ok_runs["thread_stack_setting"]},
               "boundary": boundary, "singles": singles}
    save("17_rlimit_thread.json", payload)
    print("saved 17_rlimit_thread.json")


if __name__ == "__main__":
    main()
