#!/usr/bin/env python3
"""Runs one loopguard.py check (or the stress loop) in this process and prints JSON."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time

import loopguard


async def noop() -> str:
    await asyncio.sleep(0)
    return "pong"


async def sleeper() -> None:
    await asyncio.sleep(3600)


def first_line(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def check(name: str) -> tuple[str, bool]:
    if name == "classify_no_current":
        value = loopguard.classify(RuntimeError(
            "There is no current event loop in thread 'MainThread'."))
        return value, value == "no_current_loop"
    if name == "classify_no_current_worker":
        value = loopguard.classify(RuntimeError(
            "There is no current event loop in thread 'worker-a'."))
        return value, value == "no_current_loop"
    if name == "classify_no_running":
        value = loopguard.classify(RuntimeError("no running event loop"))
        return value, value == "no_running_loop"
    if name == "classify_closed":
        value = loopguard.classify(RuntimeError("Event loop is closed"))
        return value, value == "closed_loop"
    if name == "classify_nested_run":
        value = loopguard.classify(RuntimeError(
            "asyncio.run() cannot be called from a running event loop"))
        return value, value == "nested_run"
    if name == "classify_runner_nested":
        value = loopguard.classify(RuntimeError(
            "Runner.run() cannot be called from a running event loop"))
        return value, value == "nested_run"
    if name == "classify_already_running":
        value = loopguard.classify(RuntimeError("This event loop is already running"))
        return value, value == "already_running"
    if name == "classify_another_running":
        value = loopguard.classify(RuntimeError(
            "Cannot run the event loop while another loop is running"))
        return value, value == "another_running"
    if name == "classify_other_runtime":
        value = loopguard.classify(RuntimeError("something else"))
        return value, value == "other"
    if name == "classify_value_error":
        value = loopguard.classify(ValueError(
            "There is no current event loop in thread 'x'."))
        return value, value == "other"
    if name == "classify_stopped_early":
        value = loopguard.classify(RuntimeError("Event loop stopped before Future completed."))
        return value, value == "stopped_early"
    if name == "run_value":
        value = loopguard.run(noop())
        return value, value == "pong"
    if name == "run_twice":
        first = loopguard.run(noop())
        second = loopguard.run(noop())
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        text = f"{first} {second} after={after}"
        return text, text == "pong pong after=no_current_loop"
    if name == "run_nested":
        async def outer() -> str:
            try:
                loopguard.run(noop())
            except RuntimeError as exc:
                return f"{loopguard.classify(exc)} {exc}"
            return "no error"

        text = asyncio.run(outer())
        return text, text == ("nested_run asyncio.run() cannot be called "
                              "from a running event loop")
    if name == "running_loop_inside":
        async def probe() -> str:
            return f"same={loopguard.running_loop() is asyncio.get_running_loop()}"

        text = asyncio.run(probe())
        return text, text == "same=True"
    if name == "running_loop_outside":
        loopguard.run(noop())
        try:
            loopguard.running_loop()
            text = "returned"
        except RuntimeError as exc:
            text = f"{loopguard.classify(exc)} {exc}"
        return text, text == "no_running_loop no running event loop"
    if name == "run_in_thread_value":
        box: dict = {}

        def factory():
            box["thread"] = threading.current_thread().name
            return noop()

        value = loopguard.run_in_thread(factory)
        text = f"{value} thread={box['thread']}"
        return text, text == "pong thread=loopguard-1"
    if name == "run_in_thread_name":
        box = {}

        def factory():
            box["thread"] = threading.current_thread().name
            return noop()

        value = loopguard.run_in_thread(factory, name="worker-7")
        text = f"{value} thread={box['thread']}"
        return text, text == "pong thread=worker-7"
    if name == "run_in_thread_error":
        async def boom() -> str:
            raise ValueError("boom")

        try:
            loopguard.run_in_thread(boom)
            text = "no error"
        except ValueError as exc:
            text = first_line(exc)
        return text, text == "ValueError: boom"
    if name == "run_in_thread_cancelled":
        async def cancelled() -> str:
            raise asyncio.CancelledError("cancelled in worker")

        try:
            loopguard.run_in_thread(cancelled)
            text = "no error"
        except asyncio.CancelledError as exc:
            text = first_line(exc)
        except BaseException as exc:  # noqa: BLE001
            text = first_line(exc)
        return text, text == "CancelledError: cancelled in worker"
    if name == "thread_loop_current":
        with loopguard.thread_loop() as loop:
            same = asyncio.get_event_loop() is loop
            closed = loop.is_closed()
        text = f"current={same} closed_inside={closed}"
        return text, text == "current=True closed_inside=False"
    if name == "thread_loop_after":
        with loopguard.thread_loop() as loop:
            pass
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        text = f"closed={loop.is_closed()} after={after}"
        return text, text == "closed=True after=no_current_loop"
    if name == "thread_loop_cancels_pending":
        import gc
        import logging

        records: list[str] = []

        class Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(record.getMessage())

        handler = Capture()
        logger = logging.getLogger("asyncio")
        logger.addHandler(handler)
        with loopguard.thread_loop() as loop:
            task = loop.create_task(sleeper())
            loop.run_until_complete(asyncio.sleep(0))
        cancelled = task.cancelled()
        closed = loop.is_closed()
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        del task
        gc.collect()
        logger.removeHandler(handler)
        destroyed = sum(1 for message in records if "Task was destroyed" in message)
        text = f"cancelled={cancelled} closed={closed} after={after} destroyed={destroyed}"
        return text, text == "cancelled=True closed=True after=no_current_loop destroyed=0"
    if name == "thread_loop_in_worker":

        loopguard.run(noop())
        box = {}

        def target() -> None:
            with loopguard.thread_loop() as loop:
                box["same"] = asyncio.get_event_loop() is loop
                box["value"] = loop.run_until_complete(noop())

        thread = threading.Thread(target=target, name="worker-a")
        thread.start()
        thread.join()
        try:
            asyncio.get_event_loop()
            main_after = "returned"
        except RuntimeError as exc:
            main_after = loopguard.classify(exc)
        text = f"worker_current={box['same']} worker={box['value']} main={main_after}"
        return text, text == "worker_current=True worker=pong main=no_current_loop"
    if name == "run_sequential_same_loop":
        async def loop_id() -> int:
            return id(asyncio.get_running_loop())

        ids = loopguard.run_sequential([loop_id, loop_id, loop_id])
        text = f"count={len(ids)} ids_equal={len(set(ids)) == 1}"
        return text, text == "count=3 ids_equal=True"
    if name == "run_sequential_after_run":
        loopguard.run(noop())
        values = loopguard.run_sequential([noop, noop])
        text = " ".join(values)
        return text, text == "pong pong"
    if name == "shutdown_cancels":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        task = loop.create_task(sleeper())
        loop.run_until_complete(asyncio.sleep(0))
        cancelled = loopguard.shutdown(loop)
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        text = (f"cancelled={cancelled} task_cancelled={task.cancelled()} "
                f"closed={loop.is_closed()} after={after}")
        return text, text == ("cancelled=1 task_cancelled=True closed=True "
                              "after=no_current_loop")
    if name == "shutdown_empty":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        cancelled = loopguard.shutdown(loop)
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        text = f"cancelled={cancelled} closed={loop.is_closed()} after={after}"
        return text, text == "cancelled=0 closed=True after=no_current_loop"
    if name == "shutdown_closed":
        loop = asyncio.new_event_loop()
        loop.close()
        cancelled = loopguard.shutdown(loop)
        try:
            asyncio.get_event_loop()
            after = "returned"
        except RuntimeError as exc:
            after = loopguard.classify(exc)
        text = f"cancelled={cancelled} closed={loop.is_closed()} after={after}"
        return text, text == "cancelled=0 closed=True after=no_current_loop"
    if name == "cancel_pending_off_slot":
        loop = asyncio.new_event_loop()
        task = loop.create_task(sleeper())
        cancelled = loopguard.cancel_pending(loop)
        text = (f"cancelled={cancelled} task_cancelled={task.cancelled()} "
                f"closed={loop.is_closed()}")
        loop.close()
        return text, text == "cancelled=1 task_cancelled=True closed=False"
    if name == "cancel_pending_running_guard":
        async def probe() -> str:
            try:
                loopguard.cancel_pending(asyncio.get_running_loop())
            except RuntimeError as exc:
                return first_line(exc)
            return "no error"

        text = asyncio.run(probe())
        return text, text == "RuntimeError: cannot cancel pending tasks on a running loop"
    if name == "runner_nested_guard":
        with asyncio.Runner() as runner:
            async def probe() -> str:
                try:
                    runner.run(noop())
                except RuntimeError as exc:
                    return f"{loopguard.classify(exc)} {exc}"
                return "no error"

            text = runner.run(probe())
        return text, text == ("nested_run Runner.run() cannot be called "
                              "from a running event loop")
    raise SystemExit(f"unknown check {name}")


CHECKS = [
    "classify_no_current", "classify_no_current_worker", "classify_no_running",
    "classify_closed", "classify_nested_run", "classify_runner_nested",
    "classify_already_running", "classify_another_running", "classify_other_runtime",
    "classify_value_error", "classify_stopped_early", "run_value", "run_twice",
    "run_nested", "running_loop_inside", "running_loop_outside", "run_in_thread_value",
    "run_in_thread_name", "run_in_thread_error", "run_in_thread_cancelled",
    "thread_loop_current", "thread_loop_after", "thread_loop_cancels_pending",
    "thread_loop_in_worker",
    "run_sequential_same_loop", "run_sequential_after_run", "shutdown_cancels",
    "shutdown_empty", "shutdown_closed", "cancel_pending_off_slot",
    "cancel_pending_running_guard", "runner_nested_guard",
]


def stress(rounds: int) -> dict:
    errors = 0
    tasks = 0
    start = time.perf_counter()
    for index in range(rounds):
        try:
            loopguard.run(noop())
            tasks += 1
            loopguard.run_in_thread(noop, name=f"stress-{index}")
            tasks += 1
            loopguard.run_sequential([noop, noop])
            tasks += 2
        except BaseException as exc:  # noqa: BLE001
            errors += 1
            print(f"stress error: {first_line(exc)}", file=sys.stderr)
    elapsed = (time.perf_counter() - start) * 1000
    return {"rounds": rounds, "tasks": tasks, "errors": errors,
            "wall_ms": round(elapsed, 3)}


def main() -> None:
    if sys.argv[1] == "stress":
        print(json.dumps(stress(50)))
        return
    name = sys.argv[1]
    result, ok = check(name)
    print(json.dumps({"check": name, "result": result, "ok": ok}, ensure_ascii=False))


if __name__ == "__main__":
    main()
