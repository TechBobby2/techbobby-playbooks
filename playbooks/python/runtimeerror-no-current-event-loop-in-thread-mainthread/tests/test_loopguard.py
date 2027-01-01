from __future__ import annotations

import asyncio
import threading
import warnings

import pytest

import loopguard


async def noop() -> str:
    await asyncio.sleep(0)
    return "pong"


@pytest.fixture(autouse=True)
def clean_slot():
    yield
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            loop = asyncio.get_event_loop_policy().get_event_loop()
        except RuntimeError:
            loop = None
    asyncio.set_event_loop(None)
    if loop is not None and not loop.is_closed():
        loop.close()


@pytest.mark.parametrize("message, expected", [
    ("There is no current event loop in thread 'MainThread'.", "no_current_loop"),
    ("There is no current event loop in thread 'worker-a'.", "no_current_loop"),
    ("no running event loop", "no_running_loop"),
    ("Event loop is closed", "closed_loop"),
    ("asyncio.run() cannot be called from a running event loop", "nested_run"),
    ("Runner.run() cannot be called from a running event loop", "nested_run"),
    ("This event loop is already running", "already_running"),
    ("Cannot run the event loop while another loop is running", "another_running"),
    ("something else", "other"),
])
def test_classify_runtime_errors(message, expected):
    assert loopguard.classify(RuntimeError(message)) == expected


def test_classify_non_runtime_error_is_other():
    assert loopguard.classify(ValueError("There is no current event loop in thread 'x'.")) == "other"


def test_run_returns_value_and_clears_slot():
    assert loopguard.run(noop()) == "pong"
    with pytest.raises(RuntimeError) as caught:
        asyncio.get_event_loop()
    assert loopguard.classify(caught.value) == "no_current_loop"
    assert str(caught.value) == "There is no current event loop in thread 'MainThread'."


def test_run_twice_works():
    assert loopguard.run(noop()) == "pong"
    assert loopguard.run(noop()) == "pong"


def test_run_inside_running_loop_is_refused():
    async def outer() -> str:
        with pytest.raises(RuntimeError) as caught:
            loopguard.run(noop())
        return f"{loopguard.classify(caught.value)} {caught.value}"

    text = asyncio.run(outer())
    assert text == "nested_run asyncio.run() cannot be called from a running event loop"


def test_running_loop_inside_coroutine():
    async def probe():
        return loopguard.running_loop() is asyncio.get_running_loop()

    assert asyncio.run(probe()) is True


def test_running_loop_outside_coroutine():
    loopguard.run(noop())
    with pytest.raises(RuntimeError) as caught:
        loopguard.running_loop()
    assert str(caught.value) == "no running event loop"


def test_run_in_thread_default_and_custom_name():
    box = {}

    def factory():
        box["name"] = threading.current_thread().name
        return noop()

    assert loopguard.run_in_thread(factory) == "pong"
    assert box["name"].startswith("loopguard-")

    assert loopguard.run_in_thread(factory, name="worker-7") == "pong"
    assert box["name"] == "worker-7"


def test_run_in_thread_re_raises():
    async def boom() -> str:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        loopguard.run_in_thread(boom)


def test_thread_loop_sets_and_closes():
    with loopguard.thread_loop() as loop:
        assert asyncio.get_event_loop() is loop
        assert loop.is_closed() is False
    assert loop.is_closed() is True
    with pytest.raises(RuntimeError):
        asyncio.get_event_loop()


def test_runner_loop_after_close_clears_slot():
    with asyncio.Runner() as runner:
        first = runner.run(noop())
        second = runner.run(noop())
        same = runner.get_loop() is runner.get_loop()
    assert (first, second, same) == ("pong", "pong", True)
    with pytest.raises(RuntimeError) as caught:
        asyncio.get_event_loop()
    assert loopguard.classify(caught.value) == "no_current_loop"


def test_run_sequential_uses_one_loop():
    async def loop_id() -> int:
        return id(asyncio.get_running_loop())

    ids = loopguard.run_sequential([loop_id, loop_id, loop_id])
    assert len(ids) == 3 and len(set(ids)) == 1


def test_shutdown_cancels_pending_task():
    async def sleeper() -> None:
        await asyncio.sleep(3600)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    task = loop.create_task(sleeper())
    loop.run_until_complete(asyncio.sleep(0))
    assert loopguard.shutdown(loop) == 1
    assert task.cancelled() is True
    assert loop.is_closed() is True
    with pytest.raises(RuntimeError):
        asyncio.get_event_loop()


def test_runner_run_guard_inside_loop():
    with asyncio.Runner() as runner:
        async def probe() -> str:
            with pytest.raises(RuntimeError) as caught:
                runner.run(noop())
            return f"{loopguard.classify(caught.value)} {caught.value}"

        text = runner.run(probe())
    assert text == "nested_run Runner.run() cannot be called from a running event loop"


def test_shutdown_empty_loop():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    assert loopguard.shutdown(loop) == 0
    assert loop.is_closed() is True


def test_classify_stopped_early_and_cancelled():
    assert loopguard.classify(
        RuntimeError("Event loop stopped before Future completed.")) == "stopped_early"
    assert loopguard.classify(asyncio.CancelledError("cancelled")) == "other"


def test_run_in_thread_carries_cancelled_error():
    async def cancelled() -> str:
        raise asyncio.CancelledError("cancelled in worker")

    with pytest.raises(asyncio.CancelledError, match="cancelled in worker"):
        loopguard.run_in_thread(cancelled)


def test_run_in_thread_carries_factory_error():
    def broken():
        raise ValueError("factory broke")

    with pytest.raises(ValueError, match="factory broke"):
        loopguard.run_in_thread(broken)


def test_thread_loop_clears_after_body_raises():
    with pytest.raises(ValueError, match="inside"):
        with loopguard.thread_loop() as loop:
            raise ValueError("inside")
    assert loop.is_closed() is True
    with pytest.raises(RuntimeError):
        asyncio.get_event_loop()


def test_thread_loop_does_not_restore_an_earlier_loop():
    with loopguard.thread_loop() as outer:
        with loopguard.thread_loop():
            pass
        assert outer.is_closed() is False
        with pytest.raises(RuntimeError):
            asyncio.get_event_loop()
    assert outer.is_closed() is True


def test_shutdown_on_closed_loop_returns_zero():
    loop = asyncio.new_event_loop()
    loop.close()
    assert loopguard.shutdown(loop) == 0
    assert loop.is_closed() is True


def test_cancel_pending_on_loop_that_is_not_current():
    async def sleeper() -> None:
        await asyncio.sleep(3600)

    loop = asyncio.new_event_loop()
    task = loop.create_task(sleeper())
    assert loopguard.cancel_pending(loop) == 1
    assert task.cancelled() is True
    assert loop.is_closed() is False
    loop.close()


def test_cancel_pending_refuses_running_loop():
    async def probe() -> str:
        with pytest.raises(RuntimeError, match="cannot cancel pending tasks on a running loop"):
            loopguard.cancel_pending(asyncio.get_running_loop())
        return "guarded"

    assert asyncio.run(probe()) == "guarded"


def test_run_sequential_empty_returns_empty_list():
    assert loopguard.run_sequential([]) == []


def test_run_rejects_a_non_coroutine_like_asyncio_run():
    with pytest.raises(ValueError, match="a coroutine was expected"):
        loopguard.run(123)  # type: ignore[arg-type]


def test_thread_loop_cancels_pending_tasks_without_destroyed_warning():
    import gc
    import logging

    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    async def sleeper() -> None:
        await asyncio.sleep(3600)

    handler = Capture()
    logger = logging.getLogger("asyncio")
    logger.addHandler(handler)
    try:
        with loopguard.thread_loop() as loop:
            task = loop.create_task(sleeper())
            loop.run_until_complete(asyncio.sleep(0))
        cancelled = task.cancelled()
        closed = loop.is_closed()
        del task
        gc.collect()
    finally:
        logger.removeHandler(handler)
    assert cancelled is True
    assert closed is True
    assert not any("Task was destroyed" in message for message in records)
