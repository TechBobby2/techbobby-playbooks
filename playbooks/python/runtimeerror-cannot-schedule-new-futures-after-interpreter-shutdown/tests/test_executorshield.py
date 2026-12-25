"""The classifier, state reader, safe_submit, SubmitGate, join_executor and CLI."""
from __future__ import annotations

import concurrent.futures as cf
import json
import threading
import time

import pytest

import executorshield as shield


MESSAGES = [
    ("cannot schedule new futures after shutdown", "after-shutdown"),
    ("RuntimeError: cannot schedule new futures after interpreter shutdown",
     "after-interpreter-shutdown"),
    ("Executor shutdown has been called", "asyncio-executor-shutdown"),
    ("RuntimeError: Event loop is closed", "loop-closed"),
    ("can't register atexit after shutdown", "atexit-registration-closed"),
    ("BrokenThreadPool: A thread initializer failed, the thread pool is not usable anymore",
     "brokenthreadpool"),
    ("BrokenProcessPool: A child process terminated abruptly, the process pool is not usable anymore",
     "brokenprocesspool"),
    ("The executor did not finishing joining its threads within 0.03 seconds.",
     "shutdown-timeout"),
]


@pytest.mark.parametrize("message,kind", MESSAGES)
def test_classify_known_messages(message, kind):
    assert shield.classify(message) == kind
    assert shield.classify(RuntimeError(message)) == kind


def test_classify_prefers_interpreter_shutdown_over_short():
    long = "cannot schedule new futures after interpreter shutdown"
    assert shield.classify(long) == "after-interpreter-shutdown"
    assert shield.classify("cannot schedule new futures after shutdown") == "after-shutdown"


def test_classify_unknown_is_not_executor_error():
    assert shield.classify(ValueError("boom")) == "not-executor-error"
    assert shield.classify("plain log line") == "not-executor-error"


def test_explain_contains_kind_owner_first_and_class():
    line = shield.explain(RuntimeError("cannot schedule new futures after shutdown"))
    assert line.startswith("RuntimeError [after-shutdown] cannot schedule new futures after shutdown")
    assert " | owner=" in line and " | first=" in line
    assert shield.explain("Executor shutdown has been called").startswith(
        "message [asyncio-executor-shutdown]")


def test_executor_state_before_and_after_submit():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    state = shield.executor_state(pool)
    assert state == {"class": "ThreadPoolExecutor", "shutdown": False,
                     "alive_threads": 0, "queued": 0}
    pool.submit(lambda: 1).result()
    state = shield.executor_state(pool)
    assert state["shutdown"] is False and state["alive_threads"] == 1
    pool.shutdown()
    state = shield.executor_state(pool)
    assert state["shutdown"] is True and state["alive_threads"] == 0


def test_safe_submit_open_and_closed():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    ok = shield.safe_submit(pool, lambda: 5)
    assert ok["submitted"] is True and ok["future"].result() == 5 and ok["reason"] == ""
    pool.shutdown()
    late = shield.safe_submit(pool, lambda: 6)
    assert late["submitted"] is False and late["future"] is None
    assert late["reason"] == "after-shutdown"
    assert late["message"] == "cannot schedule new futures after shutdown"


def test_safe_submit_reraises_non_shutdown_error():
    class Broken:
        def submit(self, *args, **kwargs):
            raise RuntimeError("something else broke")
    with pytest.raises(RuntimeError, match="something else broke"):
        shield.safe_submit(Broken(), lambda: 1)


def test_submit_gate_accepts_then_rejects():
    gate = shield.SubmitGate(max_workers=2)
    futures = [gate.submit(lambda n=n: n, n) for n in range(1, 5)]
    assert [future.result(timeout=2) for future in futures] == [1, 2, 3, 4]
    gate.close()
    assert gate.submit(lambda: 99) is None
    stats = gate.stats()
    assert stats["submitted"] == 4 and stats["rejected"] == 1
    assert stats["closed"] is True and stats["shutdown"] is True


def test_submit_gate_closed_pool_behind_gate_marks_reason():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    gate = shield.SubmitGate(pool)
    pool.shutdown()
    assert gate.submit(lambda: 1) is None
    stats = gate.stats()
    assert stats["closed"] is True and stats["rejected"] == 1
    assert stats["last_reason"] == "after-shutdown"


def test_submit_gate_context_manager_closes():
    with shield.SubmitGate(max_workers=1) as gate:
        assert gate.submit(lambda: 3).result(timeout=2) == 3
    assert gate.stats()["closed"] is True
    assert gate.submit(lambda: 4) is None


def test_submit_gate_concurrent_submit_is_counted_once():
    gate = shield.SubmitGate(max_workers=1)
    gate.close()
    barrier = threading.Barrier(8)
    results = []

    def worker():
        barrier.wait()
        results.append(gate.submit(lambda: 1))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [None] * 8
    assert gate.stats()["rejected"] == 8


def test_submit_gate_close_does_not_deadlock_when_running_task_submits():
    gate = shield.SubmitGate(max_workers=1)
    started = threading.Event()
    outcome = {}

    def task():
        started.set()
        time.sleep(0.05)
        begin = time.perf_counter()
        outcome["result"] = gate.submit(lambda: 99)
        outcome["elapsed"] = time.perf_counter() - begin

    gate.submit(task)
    assert started.wait(2)
    finished = threading.Event()

    def closer():
        gate.close(wait=True)
        finished.set()

    thread = threading.Thread(target=closer)
    thread.start()
    assert finished.wait(2), "close(wait=True) deadlocked on a task calling submit()"
    thread.join()
    assert outcome["result"] is None
    assert outcome["elapsed"] < 0.5
    assert gate.stats()["rejected"] == 1


def test_submit_gate_late_submit_is_not_blocked_by_close_wait():
    gate = shield.SubmitGate(max_workers=1)
    started = threading.Event()
    release = threading.Event()

    def task():
        started.set()
        release.wait(2)

    gate.submit(task)
    assert started.wait(2)
    thread = threading.Thread(target=gate.close, kwargs={"wait": True})
    thread.start()
    deadline = time.monotonic() + 2
    while not gate.stats()["closed"] and time.monotonic() < deadline:
        time.sleep(0.001)
    begin = time.perf_counter()
    late = gate.submit(lambda: 1)
    elapsed = time.perf_counter() - begin
    assert late is None and elapsed < 0.2
    release.set()
    thread.join(2)
    assert not thread.is_alive()


def test_join_executor_rejects_process_pool():
    pool = cf.ProcessPoolExecutor(max_workers=1)
    try:
        with pytest.raises(TypeError, match="ThreadPoolExecutor"):
            shield.join_executor(pool, timeout=1.0)
    finally:
        pool.shutdown(wait=True)


def test_join_executor_waits_for_short_task():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    pool.submit(time.sleep, 0.05)
    report = shield.join_executor(pool, timeout=1.0)
    assert report["threads"] == 1 and report["alive"] == 0 and report["timed_out"] is False
    assert 40 <= report["elapsed_ms"] <= 500


def test_join_executor_reports_timeout():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    release = threading.Event()
    pool.submit(release.wait, 2)
    report = shield.join_executor(pool, timeout=0.02)
    assert report["alive"] == 1 and report["timed_out"] is True
    release.set()
    pool.shutdown(wait=True)


def test_cli_json_and_message(capsys):
    assert shield.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["executor"] == {"class": "ThreadPoolExecutor", "shutdown": False,
                                   "alive_threads": 0, "queued": 0}
    assert "[after-interpreter-shutdown]" in payload["sample"]
    assert shield.main(["--message", "Event loop is closed"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "kind: loop-closed" and len(lines) == 3


def test_cli_plain_prints_three_lines(capsys):
    assert shield.main([]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("executor state: class=ThreadPoolExecutor shutdown=False")
    assert "SubmitGate.submit() returns None" in lines[2]
