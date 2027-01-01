"""Helpers that run coroutines without relying on whichever loop happens to be current.

The default asyncio policy stores one current loop per thread in a threading.local
slot. It creates a loop on the first get_event_loop() call in the main thread only,
clears the slot when asyncio.run() returns, and never touches another thread's slot.
Each helper below asks for a loop explicitly instead of assuming one.
"""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

T = TypeVar("T")

_NO_CURRENT = "There is no current event loop in thread"


def classify(exc: BaseException) -> str:
    """Return a short tag for the RuntimeError messages asyncio raises about loops."""
    if not isinstance(exc, RuntimeError):
        return "other"
    text = str(exc)
    if text.startswith(_NO_CURRENT):
        return "no_current_loop"
    if text == "no running event loop":
        return "no_running_loop"
    if text == "Event loop is closed":
        return "closed_loop"
    if text in ("asyncio.run() cannot be called from a running event loop",
                "Runner.run() cannot be called from a running event loop"):
        return "nested_run"
    if text == "This event loop is already running":
        return "already_running"
    if text == "Cannot run the event loop while another loop is running":
        return "another_running"
    if text == "Event loop stopped before Future completed.":
        return "stopped_early"
    return "other"


def run(coro: Coroutine[Any, Any, T]) -> T:
    """Run one coroutine on a fresh loop and close that loop (asyncio.run)."""
    return asyncio.run(coro)


def running_loop() -> asyncio.AbstractEventLoop:
    """Return the loop running in this thread, or raise RuntimeError('no running event loop')."""
    return asyncio.get_running_loop()


def run_in_thread(factory: Callable[[], Coroutine[Any, Any, T]],
                  name: str | None = None) -> T:
    """Run factory() in a new thread with its own loop and return the result.

    An exception from inside the thread, CancelledError included, is re-raised in the caller.
    """
    box: dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = asyncio.run(factory())
        except BaseException as exc:  # noqa: BLE001 - carried to the calling thread
            box["error"] = exc

    thread = threading.Thread(target=target,
                              name=name or f"loopguard-{threading.active_count()}")
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box["value"]  # type: ignore[return-value]


@contextmanager
def thread_loop() -> Iterator[asyncio.AbstractEventLoop]:
    """Make a new loop current in this thread, then cancel pending tasks, clear and close it.

    Unfinished tasks are cancelled in finally so that closing the loop does not leave
    "Task was destroyed but it is pending!" behind. The slot is set to None in finally; a loop
    that was current before entering is not restored.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        yield loop
    finally:
        try:
            cancel_pending(loop)
        finally:
            asyncio.set_event_loop(None)
            loop.close()


def run_sequential(factories: list[Callable[[], Coroutine[Any, Any, T]]]) -> list[T]:
    """Run several coroutine factories one after another on one Runner loop."""
    with asyncio.Runner() as runner:
        return [runner.run(factory()) for factory in factories]


def cancel_pending(loop: asyncio.AbstractEventLoop) -> int:
    """Cancel every unfinished task on a loop and wait for the cancellations.

    The loop must not be running.
    """
    if loop.is_running():
        raise RuntimeError("cannot cancel pending tasks on a running loop")
    pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
    for task in pending:
        task.cancel()
    if pending:
        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
    return len(pending)


def shutdown(loop: asyncio.AbstractEventLoop) -> int:
    """Cancel pending tasks, clear this thread's loop slot and close the loop.

    The loop must not be running.
    """
    cancelled = cancel_pending(loop)
    asyncio.set_event_loop(None)
    loop.close()
    return cancelled
