"""A live re-run of the six shutdown paths in fresh interpreters."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"


def run_py(code: str, timeout: float = 60):
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=timeout, cwd=SANDBOX)


def last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    raise AssertionError("no JSON line")


def test_explicit_shutdown_message_live():
    code = ("import concurrent.futures as cf, json\n"
            "ex = cf.ThreadPoolExecutor(max_workers=1)\n"
            "ex.submit(lambda: 1).result()\n"
            "ex.shutdown()\n"
            "try:\n    ex.submit(lambda: 2)\n"
            "except RuntimeError as exc:\n"
            "    print(json.dumps({'message': str(exc), 'self_shutdown': ex._shutdown}))\n")
    data = last_json(run_py(code).stdout)
    assert data == {"message": "cannot schedule new futures after shutdown", "self_shutdown": True}


def test_explicit_wait_false_keeps_queued_work_running_live():
    code = ("import concurrent.futures as cf, json, threading, time\n"
            "gate = threading.Event()\n"
            "ex = cf.ThreadPoolExecutor(max_workers=1)\n"
            "first = ex.submit(gate.wait, 2)\n"
            "rest = [ex.submit(lambda n=n: n) for n in range(1, 4)]\n"
            "start = time.perf_counter()\n"
            "ex.shutdown(wait=False, cancel_futures=True)\n"
            "elapsed = (time.perf_counter() - start) * 1000\n"
            "cancelled = sum(1 for f in rest if f.cancelled())\n"
            "finished = sum(1 for f in rest if f.done() and not f.cancelled())\n"
            "gate.set()\n"
            "first.result(timeout=2)\n"
            "print(json.dumps({'elapsed_under_20': elapsed < 20, 'cancelled': cancelled,\n"
            "                  'finished': finished}))\n")
    data = last_json(run_py(code).stdout)
    assert data["elapsed_under_20"] is True
    assert data["cancelled"] == 3 and data["finished"] == 0


def test_atexit_unused_pool_long_message_live():
    # Note: a used pool is marked closed first, so use a separate unused pool for the long text.
    code = ("import atexit, concurrent.futures as cf, json, sys\n"
            "unused = cf.ThreadPoolExecutor(max_workers=1)\n"
            "used = cf.ThreadPoolExecutor(max_workers=1)\n"
            "used.submit(lambda: 0).result()\n"
            "def hook():\n"
            "    out = {'finalizing': sys.is_finalizing()}\n"
            "    for name, pool in (('unused', unused), ('used', used)):\n"
            "        try:\n            pool.submit(lambda: 1)\n"
            "        except RuntimeError as exc:\n            out[name] = str(exc)\n"
            "        else:\n            out[name] = 'no error'\n"
            "    print(json.dumps(out))\n"
            "atexit.register(hook)\n")
    data = last_json(run_py(code).stdout)
    assert data["unused"] == "cannot schedule new futures after interpreter shutdown"
    assert data["used"] == "cannot schedule new futures after shutdown"
    assert data["finalizing"] is False


def test_asyncio_shutdown_message_and_loop_closed_live():
    code = ("import asyncio, json\n"
            "loop = asyncio.new_event_loop()\n"
            "loop.run_until_complete(loop.shutdown_default_executor())\n"
            "out = {}\n"
            "for name, factory in (('run_in_executor', lambda: loop.run_in_executor(None, lambda: 1)),\n"
            "                      ('to_thread', None)):\n"
            "    try:\n"
            "        if name == 'to_thread':\n"
            "            loop.run_until_complete(asyncio.to_thread(lambda: 1))\n"
            "        else:\n"
            "            factory()\n"
            "    except RuntimeError as exc:\n        out[name] = str(exc)\n"
            "loop.close()\n"
            "try:\n    loop.run_in_executor(None, lambda: 1)\n"
            "except RuntimeError as exc:\n    out['closed'] = str(exc)\n"
            "print(json.dumps(out))\n")
    data = last_json(run_py(code).stdout)
    assert data["run_in_executor"] == "Executor shutdown has been called"
    assert data["to_thread"] == "Executor shutdown has been called"
    assert data["closed"] == "Event loop is closed"


def test_process_pool_explicit_shutdown_live():
    code = ("import concurrent.futures as cf, json\n"
            "def one():\n    return 1\n"
            "if __name__ == '__main__':\n"
            "    ex = cf.ProcessPoolExecutor(max_workers=1)\n"
            "    ex.submit(one).result()\n"
            "    ex.shutdown()\n"
            "    try:\n        ex.submit(one)\n"
            "    except RuntimeError as exc:\n"
            "        print(json.dumps({'message': str(exc)}))\n")
    data = last_json(run_py(code).stdout)
    assert data == {"message": "cannot schedule new futures after shutdown"}


def test_worker_exception_retrieved_and_stderr_clean_live():
    code = ("import concurrent.futures as cf, json\n"
            "def boom():\n    raise ValueError('live boom')\n"
            "ex = cf.ThreadPoolExecutor(max_workers=1)\n"
            "future = ex.submit(boom)\n"
            "try:\n    future.result()\n"
            "except ValueError as exc:\n    message = str(exc)\n"
            "ex.shutdown()\n"
            "print(json.dumps({'message': message, 'class': type(future.exception()).__name__}))\n")
    proc = run_py(code)
    data = last_json(proc.stdout)
    assert data == {"message": "live boom", "class": "ValueError"}
    assert proc.stderr == ""


def test_non_daemon_thread_submit_on_unused_pool_gets_long_message_live():
    code = ("import concurrent.futures as cf, json, threading, time\n"
            "ex = cf.ThreadPoolExecutor(max_workers=1)\n"
            "def worker():\n"
            "    time.sleep(0.25)\n"
            "    out = {'self_shutdown': ex._shutdown}\n"
            "    try:\n        ex.submit(lambda: 7)\n"
            "    except RuntimeError as exc:\n        out['message'] = str(exc)\n"
            "    print(json.dumps(out))\n"
            "threading.Thread(target=worker).start()\n")
    proc = run_py(code)
    data = last_json(proc.stdout)
    assert data == {"self_shutdown": False,
                    "message": "cannot schedule new futures after interpreter shutdown"}
    assert proc.stderr == ""


def test_quickfix_snippets_run_as_scripts():
    before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                            text=True, timeout=60, cwd=SANDBOX)
    assert before.returncode == 0 and before.stdout == ""
    assert before.stderr.strip().splitlines()[-1] == (
        "RuntimeError: cannot schedule new futures after interpreter shutdown")
    after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                           text=True, timeout=60, cwd=SANDBOX)
    assert after.returncode == 0 and after.stdout.strip() == "2" and after.stderr == ""


def test_daemon_thread_during_exit_gets_long_message_live():
    code = ("import concurrent.futures as cf, json, sys, threading, time\n"
            "ex = cf.ThreadPoolExecutor(max_workers=1)\n"
            "out = {}\n"
            "def daemon():\n"
            "    time.sleep(0.25)\n"
            "    out['self_shutdown'] = ex._shutdown\n"
            "    out['finalizing'] = sys.is_finalizing()\n"
            "    try:\n"
            "        ex.submit(lambda: 9)\n"
            "        out['message'] = 'no error'\n"
            "    except RuntimeError as exc:\n"
            "        out['message'] = str(exc)\n"
            "    print(json.dumps(out))\n"
            "threading.Thread(target=daemon, daemon=True).start()\n"
            "ex.submit(time.sleep, 0.6)\n")
    proc = run_py(code)
    data = last_json(proc.stdout)
    assert data == {
        "self_shutdown": False,
        "finalizing": False,
        "message": "cannot schedule new futures after interpreter shutdown",
    }
    assert proc.stderr == ""
