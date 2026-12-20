"""One scenario in a fresh interpreter. Usage: python3 case.py CELL

Writes one JSON line to stdout: {"cell": ..., "events": [...], "post": {...}}.
Every event carries a monotonic timestamp in milliseconds since process start.
"""
from __future__ import annotations

import asyncio
import gc
import json
import logging
import os
import sys
import time
import types

T0 = time.perf_counter_ns()
EVENTS: list[dict] = []
POST: dict = {}
_KEPT: list = []


def now_ms() -> float:
    return (time.perf_counter_ns() - T0) / 1e6


def record(kind: str, **fields) -> None:
    item = {"kind": kind, "t": round(now_ms(), 3)}
    item.update(fields)
    EVENTS.append(item)


def handler(loop, context):
    fut = context.get("future")
    task = context.get("task")
    exc = context.get("exception")
    shown = fut if fut is not None else task
    record("handler", message=context.get("message"), keys=sorted(context.keys()),
           exc=type(exc).__name__ if exc is not None else None,
           exc_msg=str(exc) if exc is not None else None,
           future_type=type(shown).__name__ if shown is not None else None,
           repr=repr(shown)[:260] if shown is not None else None,
           source_frames=len(context.get("source_traceback") or []))


def stderr_handler(loop, context):
    # os.write survives interpreter shutdown; record() would not be printed after it.
    os.write(2, ("TB_HANDLER " + str(context.get("message")) + "\n").encode())
    record("handler", message=context.get("message"), keys=sorted(context.keys()))


async def fail():
    record("raise", who="fail")
    raise ValueError("boom")


async def fail_later(delay: float, message: str = "boom"):
    await asyncio.sleep(delay)
    record("raise", who="fail_later")
    raise ValueError(message)


async def qworker():
    queue = asyncio.Queue()
    await queue.get()


async def await_waiter(inner):
    try:
        await inner
    except asyncio.CancelledError:
        record("await_cancelled")
        raise


async def wait_waiter(inner):
    try:
        await asyncio.wait({inner})
        record("wait_returned")
    except asyncio.CancelledError:
        record("await_cancelled")
        raise


async def stubborn_after_cancel():
    try:
        await asyncio.sleep(0.05)
    except asyncio.CancelledError:
        record("cancel_caught")
        record("raise", who="stubborn_after_cancel")
        raise ValueError("stubborn-boom")


def reference_graph(task: object) -> dict:
    """Who points at this task: frame referrers and the traceback frame chain.

    The traceback is read from the exception object the task holds, not through
    task.exception(), which would clear the flag under test.
    """
    frames = []
    other = []
    refs = gc.get_referrers(task)
    for ref in refs:
        if isinstance(ref, types.FrameType):
            holds = []
            for name, value in ref.f_locals.items():
                if value is task:
                    holds.append(name)
            frames.append({"func": ref.f_code.co_name,
                           "file": ref.f_code.co_filename.rsplit("/", 1)[-1],
                           "line": ref.f_lineno, "holds": holds})
        else:
            other.append(type(ref).__name__)
    del refs
    chain = []
    for ref in gc.get_referents(task):
        if isinstance(ref, BaseException) and ref.__traceback__ is not None:
            frame = ref.__traceback__.tb_frame
            while frame is not None:
                chain.append(frame.f_code.co_name + "@"
                             + frame.f_code.co_filename.rsplit("/", 1)[-1])
                frame = frame.f_back
    return {"frames": frames, "other": other, "chain": chain}


async def scenario(cell: str) -> None:
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(handler)
    if cell == "await_task":
        task = asyncio.create_task(fail())
        try:
            await task
        except ValueError:
            record("caught")
    elif cell == "exception_call":
        task = asyncio.create_task(fail())
        await asyncio.sleep(0.02)
        record("retrieve", via="exception", value=repr(task.exception()))
        del task
        await asyncio.sleep(0)
    elif cell == "result_call":
        task = asyncio.create_task(fail())
        await asyncio.sleep(0.02)
        try:
            task.result()
        except ValueError:
            record("caught")
        del task
        await asyncio.sleep(0)
    elif cell == "callback_reads":
        task = asyncio.create_task(fail())
        task.add_done_callback(lambda t: record("callback", exc=repr(t.exception())))
        await asyncio.sleep(0.02)
        del task
        await asyncio.sleep(0)
    elif cell == "gather_awaited":
        try:
            await asyncio.gather(fail(), fail())
        except ValueError:
            record("caught")
    elif cell == "gather_return_exceptions":
        results = await asyncio.gather(fail(), fail(), return_exceptions=True)
        record("results", types=[type(item).__name__ for item in results])
    elif cell == "taskgroup_caught":
        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(fail())
                group.create_task(fail())
        except* ValueError as group_error:
            record("group", n=len(group_error.exceptions),
                   types=sorted({type(item).__name__ for item in group_error.exceptions}))
    elif cell == "double_await":
        task = asyncio.create_task(fail())
        for index in range(2):
            try:
                await task
            except ValueError:
                record("caught", attempt=index)
        del task
        await asyncio.sleep(0)
    elif cell == "bare":
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
        await asyncio.sleep(0)
    elif cell == "bare_late":
        asyncio.create_task(fail_later(0.05))
        await asyncio.sleep(0.15)
        record("resume")
    elif cell == "kept_then_del":
        kept = [asyncio.create_task(fail())]
        await asyncio.sleep(0.05)
        record("drop", held=len(kept))
        del kept
        await asyncio.sleep(0)
    elif cell == "callback_ignores":
        task = asyncio.create_task(fail())
        task.add_done_callback(lambda t: record("callback", read=False))
        await asyncio.sleep(0.02)
        record("drop")
        del task
        await asyncio.sleep(0)
    elif cell == "cancel_after_done":
        task = asyncio.create_task(fail())
        await asyncio.sleep(0.02)
        record("cancel", returned=task.cancel())
        del task
        await asyncio.sleep(0)
    elif cell == "gather_discarded":
        asyncio.gather(fail(), fail())
        await asyncio.sleep(0.02)
        record("resume")
    elif cell == "gather_kept_then_del":
        outer = asyncio.gather(fail(), fail())
        await asyncio.sleep(0.05)
        record("drop")
        del outer
        await asyncio.sleep(0)
    elif cell == "shield_cancelled":
        inner = asyncio.create_task(fail_later(0.05, "shield-boom"))
        outer = asyncio.shield(inner)
        outer.cancel()
        try:
            await outer
        except asyncio.CancelledError:
            record("outer_cancelled")
        del inner
        await asyncio.sleep(0.15)
        record("resume")
    elif cell == "bare_debug":
        loop.set_debug(True)
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "run_exit_pending":
        _KEPT.append(asyncio.create_task(asyncio.sleep(10)))
        await asyncio.sleep(0.01)
        record("resume")
    elif cell == "run_exit_stubborn":
        async def stubborn():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                record("cancel_caught")
                raise ValueError("refused-cancel")
        _KEPT.append(asyncio.create_task(stubborn()))
        await asyncio.sleep(0.01)
        record("resume")
    elif cell == "queue_gc":
        asyncio.create_task(qworker())
        await asyncio.sleep(0.01)
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0.01)
        record("resume")
    elif cell == "run_until_complete":
        pass  # driven below
    elif cell == "kept_until_exit":
        loop.set_exception_handler(stderr_handler)
        _KEPT.append(asyncio.create_task(fail()))
        await asyncio.sleep(0.05)
        record("resume")
    elif cell == "kept_after_run_cleared":
        _KEPT.append(asyncio.create_task(fail()))
        await asyncio.sleep(0.05)
        record("resume")
    elif cell == "eager_discarded":
        loop.set_task_factory(asyncio.eager_task_factory)
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "eager_kept_del":
        loop.set_task_factory(asyncio.eager_task_factory)
        task = asyncio.create_task(fail())
        record("after_create", done=task.done())
        del task
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "default_logger":
        loop.set_exception_handler(None)

        class Capture(logging.Handler):
            def emit(self, item):
                record("logrecord", name=item.name, level=item.levelname,
                       first_line=item.getMessage().splitlines()[0] if item.getMessage() else "",
                       second_line=(item.getMessage().splitlines()[1][:120]
                                    if len(item.getMessage().splitlines()) > 1 else ""),
                       has_exc_info=bool(item.exc_info),
                       exc_type=item.exc_info[0].__name__ if item.exc_info else None)

        logger = logging.getLogger("asyncio")
        logger.addHandler(Capture())
        logger.setLevel(logging.DEBUG)
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "default_stderr":
        loop.set_exception_handler(None)
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "custom_handler_suppresses":
        asyncio.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "await_cancel_direct":
        inner = asyncio.create_task(fail_later(0.05, "direct-boom"))
        outer = asyncio.create_task(await_waiter(inner))
        await asyncio.sleep(0.01)
        record("cancel", returned=outer.cancel())
        try:
            await outer
        except asyncio.CancelledError:
            record("outer_cancelled")
        record("states", inner_done=inner.done(), inner_cancelled=inner.cancelled(),
               outer_done=outer.done(), outer_cancelled=outer.cancelled())
        del outer, inner
        await asyncio.sleep(0.01)
    elif cell == "await_cancel_stubborn":
        inner = asyncio.create_task(stubborn_after_cancel())
        outer = asyncio.create_task(await_waiter(inner))
        await asyncio.sleep(0.01)
        record("cancel", returned=outer.cancel())
        try:
            await outer
            record("outer_returned")
        except asyncio.CancelledError:
            record("outer_cancelled")
        except ValueError as exc:
            record("outer_value_error", message=str(exc))
        record("states", inner_done=inner.done(), inner_cancelled=inner.cancelled(),
               outer_done=outer.done(), outer_cancelled=outer.cancelled())
        del outer, inner
        await asyncio.sleep(0.01)
    elif cell == "await_cancel_wait":
        inner = asyncio.create_task(fail_later(0.05, "wait-boom"))
        outer = asyncio.create_task(wait_waiter(inner))
        await asyncio.sleep(0.01)
        record("cancel", returned=outer.cancel())
        try:
            await outer
        except asyncio.CancelledError:
            record("outer_cancelled")
        record("drop")
        del outer, inner
        await asyncio.sleep(0.15)
        record("resume")
    elif cell == "eager_loop_create":
        loop.set_task_factory(asyncio.eager_task_factory)
        loop.create_task(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "eager_ensure_future":
        loop.set_task_factory(asyncio.eager_task_factory)
        asyncio.ensure_future(fail())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "eager_after_suspend":
        loop.set_task_factory(asyncio.eager_task_factory)
        asyncio.create_task(fail_later(0.05))
        await asyncio.sleep(0.15)
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "eager_refs":
        loop.set_task_factory(asyncio.eager_task_factory)
        task = asyncio.create_task(fail())
        record("after_create", done=task.done())
        graph = reference_graph(task)
        record("graph", frames=graph["frames"], other=graph["other"], chain=graph["chain"])
        del graph, task
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0)
        record("resume")
    elif cell == "plain_refs":
        task = asyncio.create_task(fail())
        await asyncio.sleep(0.05)
        record("after_wait", done=task.done())
        graph = reference_graph(task)
        record("graph", frames=graph["frames"], other=graph["other"], chain=graph["chain"])
        del graph, task
        record("before_collect")
        record("collect", n=gc.collect())
        await asyncio.sleep(0)
        record("resume")
    else:
        raise SystemExit(f"unknown cell {cell!r}")


def main() -> None:
    cell = sys.argv[1]
    if cell == "run_until_complete":
        loop = asyncio.new_event_loop()
        loop.set_exception_handler(handler)

        async def body():
            asyncio.create_task(fail())
            await asyncio.sleep(0)
            record("resume")

        loop.run_until_complete(body())
        record("before_close")
        loop.close()
        record("after_close")
    elif cell in ("default_logger",):
        asyncio.run(scenario(cell))
    else:
        asyncio.run(scenario(cell))
    if cell == "kept_after_run_cleared":
        record("after_run")
        _KEPT.clear()
        record("cleared")
    if cell in ("run_exit_pending", "run_exit_stubborn"):
        task = _KEPT[0]
        POST.update({"task_cancelled": task.cancelled(), "task_done": task.done()})
    if cell == "kept_until_exit":
        os.write(2, b"TB_AFTER_RUN\n")
    print(json.dumps({"cell": cell, "events": EVENTS, "post": POST}, ensure_ascii=False))


if __name__ == "__main__":
    main()
