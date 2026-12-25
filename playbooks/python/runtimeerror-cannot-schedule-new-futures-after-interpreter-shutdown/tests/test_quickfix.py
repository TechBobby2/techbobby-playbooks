"""The two wrappers around the guard."""
from __future__ import annotations

import concurrent.futures as cf

import executorshield as shield
import quickfix


def test_submit_or_none_open_and_closed():
    pool = cf.ThreadPoolExecutor(max_workers=1)
    future = quickfix.submit_or_none(pool, lambda: 7)
    assert future.result(timeout=2) == 7
    pool.shutdown()
    assert quickfix.submit_or_none(pool, lambda: 8) is None


def test_guarded_executor_runs_and_rejects_after_exit():
    with quickfix.guarded_executor(max_workers=1) as guard:
        assert guard.submit(lambda: 5).result(timeout=2) == 5
        assert guard.stats()["submitted"] == 1
    assert guard.stats()["closed"] is True
    assert guard.submit(lambda: 6) is None
    assert guard.stats()["rejected"] == 1


def test_guarded_executor_returns_submit_gate():
    guard = quickfix.guarded_executor(max_workers=1)
    assert isinstance(guard, shield.SubmitGate)
    assert guard.submit(lambda: 1).result(timeout=2) == 1
    guard.close()
    assert guard.stats()["closed"] is True
