"""32 cancellation cells x 5 fork-isolated runs: where asyncio.CancelledError lands and when it vanishes.

    python3 probes/02_cells.py    # writes results/02_cells.json
"""
from __future__ import annotations

import asyncio
import gc
import json
import os
import threading
import time

from common import save

RUNS_EACH = 5


# ------------------------------------------------------------------ delivery (8)
async def cancel_during_sleep() -> dict:
    state: dict = {}

    async def worker():
        try:
            await asyncio.sleep(10)
        finally:
            state["cleanup"] = True

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError as exc:
        outcome = "CancelledError"
        state["msg"] = str(exc)
    caller = asyncio.current_task()
    return {"outcome": outcome, "cancel_ret": ret, "cancelled": task.cancelled(),
            "cancelling": task.cancelling(), "cleanup": state.get("cleanup", False),
            "msg": state.get("msg", ""), "caller_cancelling": caller.cancelling()}


async def cancel_before_start() -> dict:
    state = {"body_started": False}

    async def worker():
        state["body_started"] = True
        await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "body_started": state["body_started"],
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def cancel_after_done() -> dict:
    async def worker():
        return "done-value"

    task = asyncio.create_task(worker())
    value = await task
    ret = task.cancel()
    return {"outcome": "NoException", "cancel_ret": ret, "returned_value": value,
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def cancel_during_sync_sleep() -> dict:
    loop = asyncio.get_running_loop()
    state: dict = {}

    async def worker():
        time.sleep(0.1)
        await asyncio.sleep(0)
        state["past_await"] = True

    def request_cancel():
        state["requested_at"] = time.monotonic()
        loop.call_soon_threadsafe(task.cancel)

    started = time.monotonic()
    task = asyncio.create_task(worker())
    timer = threading.Timer(0.02, request_cancel)
    timer.start()
    await asyncio.sleep(0.01)
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    finished = time.monotonic()
    timer.cancel()
    requested = state.get("requested_at", started)
    return {"outcome": outcome, "elapsed_ms": round((finished - started) * 1000, 1),
            "request_at_ms": round((requested - started) * 1000, 1),
            "after_request_ms": round((finished - requested) * 1000, 1),
            "past_await": state.get("past_await", False), "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def cancel_with_message() -> dict:
    async def worker():
        await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel("draining")
    try:
        await task
        return {"outcome": "returned"}
    except asyncio.CancelledError as exc:
        return {"outcome": "CancelledError", "cancel_ret": ret, "msg": str(exc),
                "arg_count": len(exc.args), "cancelled": task.cancelled(),
                "cancelling": task.cancelling()}


async def cancel_twice() -> dict:
    async def worker():
        await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    first = task.cancel()
    second = task.cancel()
    before = task.cancelling()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": first, "second_cancel_ret": second,
            "cancelling_before_await": before, "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def cancel_self_then_await() -> dict:
    state: dict = {}

    async def worker():
        task = asyncio.current_task()
        state["cancel_ret"] = task.cancel()
        try:
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            state["caught"] = True
            return "caught-own-cancel"

    task = asyncio.create_task(worker())
    value = await task
    return {"outcome": "returned", "returned_value": value, "cancel_ret": state["cancel_ret"],
            "caught": state.get("caught", False), "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def cancel_cleanup_finally() -> dict:
    state: dict = {"steps": []}

    async def worker():
        try:
            await asyncio.sleep(10)
        finally:
            state["steps"].append("start")
            await asyncio.sleep(0.05)
            state["steps"].append("end")

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    started = time.monotonic()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cleanup": " ".join(state["steps"]), "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


# ------------------------------------------------------------------ swallow (8)
async def swallow_bare_except() -> dict:
    async def worker():
        try:
            await asyncio.sleep(10)
        except:                                                 # noqa: E722 - the bug
            return "swallowed"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    value = await task
    return {"outcome": "returned", "returned_value": value, "cancel_ret": ret,
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def swallow_base_exception() -> dict:
    async def worker():
        try:
            await asyncio.sleep(10)
        except BaseException:
            return "swallowed"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    value = await task
    return {"outcome": "returned", "returned_value": value, "cancel_ret": ret,
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def catch_exception_only() -> dict:
    async def worker():
        try:
            await asyncio.sleep(10)
        except Exception:
            return "caught-exception"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def catch_reraise() -> dict:
    state: dict = {}

    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["caught"] = True
            state["cleanup"] = "handled then re-raised"
            raise

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "caught": state.get("caught", False),
            "cleanup": state.get("cleanup", ""), "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def catch_uncancel_return() -> dict:
    state: dict = {}

    async def worker():
        task = asyncio.current_task()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["before"] = task.cancelling()
            state["after"] = task.uncancel()
            return "uncancelled"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    value = await task
    return {"outcome": "returned", "returned_value": value, "cancel_ret": ret,
            "cancelling_before": state["before"], "cancelling_after": state["after"],
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def catch_uncancel_reraise() -> dict:
    async def worker():
        task = asyncio.current_task()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            task.uncancel()
            raise

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def swallow_keep_waiting() -> dict:
    state: dict = {}

    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["caught1"] = True
            await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.sleep(0.05)
    state["pending_after_50ms"] = not task.done()
    state["cancelled_after_50ms"] = task.cancelled()
    state["cancelling_after_50ms"] = task.cancelling()
    task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "caught": state.get("caught1", False),
            "pending_after_50ms": state["pending_after_50ms"],
            "cancelled_after_50ms": state["cancelled_after_50ms"],
            "cancelling_after_50ms": state["cancelling_after_50ms"],
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def swallow_return_later() -> dict:
    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            await asyncio.sleep(0.05)
            return "returned-after-delay"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    started = time.monotonic()
    value = await task
    return {"outcome": "returned", "returned_value": value,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


# ------------------------------------------------------------------ scope: timeout, shield, gather, TaskGroup (15)
async def timeout_cm_expired() -> dict:
    current = asyncio.current_task()
    started = time.monotonic()
    try:
        async with asyncio.timeout(0.05):
            await asyncio.sleep(1)
        outcome = "NoException"
    except TimeoutError:
        outcome = "TimeoutError"
    return {"outcome": outcome, "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelling": current.cancelling(), "cancelled": current.cancelled()}


async def timeout_cm_swallow() -> dict:
    current = asyncio.current_task()
    started = time.monotonic()
    value = ""
    try:
        async with asyncio.timeout(0.05):
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                value = "returned-inside-timeout"
        outcome = "returned"
    except TimeoutError:
        outcome = "TimeoutError"
    return {"outcome": outcome, "returned_value": value,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelling": current.cancelling(), "cancelled": current.cancelled()}


async def timeout_cm_uncancel_return() -> dict:
    current = asyncio.current_task()
    state: dict = {}
    value = ""
    try:
        async with asyncio.timeout(0.05):
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                state["uncancel_ret"] = current.uncancel()
                value = "returned-after-uncancel"
        outcome = "returned"
    except TimeoutError:
        outcome = "TimeoutError"
    return {"outcome": outcome, "returned_value": value, "uncancel_ret": state["uncancel_ret"],
            "cancelling": current.cancelling(), "cancelled": current.cancelled()}


async def timeout_cm_outer_cancel() -> dict:
    async def worker():
        async with asyncio.timeout(5):
            await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    ret = task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "cancelled": task.cancelled(),
            "cancelling": task.cancelling()}


async def wait_for_timeout() -> dict:
    current = asyncio.current_task()
    started = time.monotonic()
    try:
        await asyncio.wait_for(asyncio.sleep(1), 0.05)
        outcome = "NoException"
    except TimeoutError:
        outcome = "TimeoutError"
    return {"outcome": outcome, "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelling": current.cancelling(), "cancelled": current.cancelled()}


async def wait_for_inner_swallows() -> dict:
    current = asyncio.current_task()

    async def slow():
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            await asyncio.sleep(0.05)
            return "late-result"

    started = time.monotonic()
    value = ""
    try:
        value = await asyncio.wait_for(slow(), 0.05)
        outcome = "returned"
    except TimeoutError:
        outcome = "TimeoutError"
    return {"outcome": outcome, "returned_value": value,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelling": current.cancelling(), "cancelled": current.cancelled()}


async def shield_outer_cancel() -> dict:
    state: dict = {}

    async def inner():
        await asyncio.sleep(0.15)
        state["inner_done"] = True
        return "inner-done"

    async def outer(inner_task):
        try:
            await asyncio.shield(inner_task)
        except asyncio.CancelledError:
            state["inner_cancelled_now"] = inner_task.cancelled()
            state["inner_done_now"] = inner_task.done()
            raise

    inner_task = asyncio.create_task(inner())
    outer_task = asyncio.create_task(outer(inner_task))
    await asyncio.sleep(0.02)
    outer_task.cancel()
    try:
        await outer_task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    state["inner_cancelled_after"] = inner_task.cancelled()
    state["inner_done_after"] = inner_task.done()
    await asyncio.sleep(0.2)
    state["inner_finished_later"] = bool(state.get("inner_done"))
    state["inner_cancelled_final"] = inner_task.cancelled()
    return {"outcome": outcome, "cancelled": outer_task.cancelled(),
            "cancelling": outer_task.cancelling(),
            "inner_cancelled_now": state["inner_cancelled_now"],
            "inner_done_now": state["inner_done_now"],
            "inner_cancelled_after": state["inner_cancelled_after"],
            "inner_done_after": state["inner_done_after"],
            "inner_finished_later": state["inner_finished_later"],
            "inner_cancelled_final": state["inner_cancelled_final"]}


async def shield_normal() -> dict:
    async def inner():
        await asyncio.sleep(0.02)
        return "inner-done"

    inner_task = asyncio.create_task(inner())
    value = await asyncio.shield(inner_task)
    return {"outcome": "returned", "returned_value": value,
            "inner_cancelled": inner_task.cancelled(),
            "cancelling": asyncio.current_task().cancelling()}


async def gather_outer_cancel() -> dict:
    first = asyncio.create_task(asyncio.sleep(10))
    second = asyncio.create_task(asyncio.sleep(10))
    gathered = asyncio.gather(first, second)
    await asyncio.sleep(0.01)
    ret = gathered.cancel()
    try:
        await gathered
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cancel_ret": ret, "first_cancelled": first.cancelled(),
            "second_cancelled": second.cancelled(), "gathered_cancelled": gathered.cancelled()}


async def gather_child_cancelled() -> dict:
    async def cancels():
        await asyncio.sleep(0.01)
        raise asyncio.CancelledError("child")

    async def quiet():
        await asyncio.sleep(0.2)
        return "quiet"

    sibling = asyncio.create_task(quiet())
    try:
        await asyncio.gather(cancels(), sibling)
        outcome = "returned"
        msg = ""
    except asyncio.CancelledError as exc:
        outcome = "CancelledError"
        msg = str(exc)
    result = {"outcome": outcome, "msg": msg, "sibling_cancelled": sibling.cancelled(),
              "sibling_done": sibling.done()}
    sibling.cancel()
    try:
        await sibling
    except asyncio.CancelledError:
        pass
    return result


async def gather_one_fails() -> dict:
    async def boom():
        await asyncio.sleep(0.01)
        raise ValueError("boom")

    async def quiet():
        await asyncio.sleep(0.2)
        return "quiet"

    failing = asyncio.create_task(boom())
    sibling = asyncio.create_task(quiet())
    try:
        await asyncio.gather(failing, sibling)
        outcome = "no-exception"
    except ValueError:
        outcome = "ValueError"
    result = {"outcome": outcome, "sibling_cancelled": sibling.cancelled(),
              "sibling_done": sibling.done()}
    sibling.cancel()
    try:
        await sibling
    except asyncio.CancelledError:
        pass
    return result


async def gather_return_exceptions_child() -> dict:
    async def cancelled_child():
        await asyncio.sleep(10)

    async def ok_child():
        await asyncio.sleep(0.01)
        return "ok"

    first = asyncio.create_task(cancelled_child())
    second = asyncio.create_task(ok_child())
    await asyncio.sleep(0.01)
    first.cancel()
    results = await asyncio.gather(first, second, return_exceptions=True)
    kinds = [type(item).__name__ if isinstance(item, BaseException) else str(item)
             for item in results]
    return {"outcome": "returned", "returned_value": ", ".join(kinds),
            "first_cancelled": first.cancelled(),
            "cancelling": asyncio.current_task().cancelling()}


async def taskgroup_one_fails() -> dict:
    state: dict = {}

    async def boom():
        await asyncio.sleep(0.01)
        raise ValueError("boom")

    async def sibling(name):
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state[name] = True
            raise

    outcome = "NoException"
    msg = ""
    subs = 0
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(boom())
            group.create_task(sibling("first"))
            group.create_task(sibling("second"))
    except ExceptionGroup as group_exc:
        outcome = "ExceptionGroup"
        msg = str(group_exc)
        subs = len(group_exc.exceptions)
    return {"outcome": outcome, "msg": msg, "sub_count": subs,
            "siblings_cancelled": bool(state.get("first") and state.get("second"))}


async def taskgroup_child_swallows() -> dict:
    started = time.monotonic()

    async def boom():
        await asyncio.sleep(0.01)
        raise ValueError("boom")

    async def swallows():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            await asyncio.sleep(0.1)
            return "ignored"

    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(boom())
            group.create_task(swallows())
        outcome = "NoException"
    except ExceptionGroup:
        outcome = "ExceptionGroup"
    return {"outcome": outcome, "elapsed_ms": round((time.monotonic() - started) * 1000, 1)}


async def taskgroup_child_self_cancel() -> dict:
    holder: dict = {}

    async def self_cancel():
        asyncio.current_task().cancel()
        await asyncio.sleep(0)

    outcome = "NoException"
    try:
        async with asyncio.TaskGroup() as group:
            holder["task"] = group.create_task(self_cancel())
    except BaseException as exc:                                # noqa: BLE001 - recorded
        outcome = type(exc).__name__
    child = holder["task"]
    return {"outcome": outcome, "child_cancelled": child.cancelled(),
            "child_cancelling": child.cancelling()}


async def destroyed_pending() -> dict:
    caught: list[str] = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _loop, context: caught.append(context.get("message", "")))

    async def worker():
        await asyncio.Event().wait()

    task = asyncio.create_task(worker(), name="orphan")
    await asyncio.sleep(0.01)
    del task
    gc.collect()
    await asyncio.sleep(0.01)
    return {"outcome": "warning", "message": caught[0] if caught else "",
            "warning_count": len(caught)}


CELLS = [
    # ---- delivery
    {"name": "cancel_during_sleep", "group": "delivery",
     "label": "cancel() while awaiting asyncio.sleep(10)", "fn": cancel_during_sleep},
    {"name": "cancel_before_start", "group": "delivery",
     "label": "cancel() before the task has run once", "fn": cancel_before_start},
    {"name": "cancel_after_done", "group": "delivery",
     "label": "cancel() after the task finished", "fn": cancel_after_done},
    {"name": "cancel_during_sync_sleep", "group": "delivery",
     "label": "cancel() from a thread during time.sleep(0.1)", "fn": cancel_during_sync_sleep},
    {"name": "cancel_with_message", "group": "delivery",
     "label": "cancel('draining') message", "fn": cancel_with_message},
    {"name": "cancel_twice", "group": "delivery",
     "label": "cancel() twice before the next loop cycle", "fn": cancel_twice},
    {"name": "cancel_self_then_await", "group": "delivery",
     "label": "current_task().cancel() then await", "fn": cancel_self_then_await},
    {"name": "cancel_cleanup_finally", "group": "delivery",
     "label": "finally: await sleep(0.05) then re-raise", "fn": cancel_cleanup_finally},
    # ---- swallow
    {"name": "swallow_bare_except", "group": "swallow",
     "label": "except: (bare) returns a value", "fn": swallow_bare_except},
    {"name": "swallow_base_exception", "group": "swallow",
     "label": "except BaseException: returns a value", "fn": swallow_base_exception},
    {"name": "catch_exception_only", "group": "swallow",
     "label": "except Exception: does not catch it", "fn": catch_exception_only},
    {"name": "catch_reraise", "group": "swallow",
     "label": "except CancelledError: raise (re-raise)", "fn": catch_reraise},
    {"name": "catch_uncancel_return", "group": "swallow",
     "label": "catch, task.uncancel(), return", "fn": catch_uncancel_return},
    {"name": "catch_uncancel_reraise", "group": "swallow",
     "label": "catch, task.uncancel(), re-raise", "fn": catch_uncancel_reraise},
    {"name": "swallow_keep_waiting", "group": "swallow",
     "label": "catch and await sleep(10) again", "fn": swallow_keep_waiting},
    {"name": "swallow_return_later", "group": "swallow",
     "label": "catch, await sleep(0.05), return", "fn": swallow_return_later},
    # ---- scope
    {"name": "timeout_cm_expired", "group": "scope",
     "label": "asyncio.timeout(0.05) expires", "fn": timeout_cm_expired},
    {"name": "timeout_cm_swallow", "group": "scope",
     "label": "timeout: inner except CancelledError returns", "fn": timeout_cm_swallow},
    {"name": "timeout_cm_uncancel_return", "group": "scope",
     "label": "timeout: inner uncancel() then returns", "fn": timeout_cm_uncancel_return},
    {"name": "timeout_cm_outer_cancel", "group": "scope",
     "label": "outer cancel() inside timeout(5)", "fn": timeout_cm_outer_cancel},
    {"name": "wait_for_timeout", "group": "scope",
     "label": "wait_for(sleep(1), 0.05) expires", "fn": wait_for_timeout},
    {"name": "wait_for_inner_swallows", "group": "scope",
     "label": "wait_for: inner suppresses and returns late", "fn": wait_for_inner_swallows},
    {"name": "shield_outer_cancel", "group": "scope",
     "label": "shield(inner) outer cancelled", "fn": shield_outer_cancel},
    {"name": "shield_normal", "group": "scope",
     "label": "shield(inner) control, no cancel", "fn": shield_normal},
    {"name": "gather_outer_cancel", "group": "scope",
     "label": "gather(a, b) cancelled", "fn": gather_outer_cancel},
    {"name": "gather_child_cancelled", "group": "scope",
     "label": "gather: one child raises CancelledError", "fn": gather_child_cancelled},
    {"name": "gather_one_fails", "group": "scope",
     "label": "gather: one child raises ValueError", "fn": gather_one_fails},
    {"name": "gather_return_exceptions_child", "group": "scope",
     "label": "gather(return_exceptions=True), child cancelled", "fn": gather_return_exceptions_child},
    {"name": "taskgroup_one_fails", "group": "scope",
     "label": "TaskGroup: one child raises ValueError", "fn": taskgroup_one_fails},
    {"name": "taskgroup_child_swallows", "group": "scope",
     "label": "TaskGroup: cancelled sibling swallows, 0.1 s", "fn": taskgroup_child_swallows},
    {"name": "taskgroup_child_self_cancel", "group": "scope",
     "label": "TaskGroup: child cancels itself", "fn": taskgroup_child_self_cancel},
    # ---- leak
    {"name": "destroyed_pending", "group": "leak",
     "label": "pending task dropped and garbage collected", "fn": destroyed_pending},
]

SIGNATURE = ("outcome", "returned_value", "cancel_ret", "second_cancel_ret", "cancelled",
             "cancelling", "cleanup", "caught", "msg", "body_started", "past_await",
             "cancelling_before", "cancelling_after", "cancelling_before_await",
             "cancelling_after_50ms", "pending_after_50ms", "cancelled_after_50ms",
             "inner_cancelled_now", "inner_done_now", "inner_finished_later",
             "inner_cancelled_final", "first_cancelled", "second_cancelled",
             "gathered_cancelled", "sibling_cancelled", "sibling_done", "sub_count",
             "siblings_cancelled", "child_cancelled", "child_cancelling", "uncancel_ret",
             "arg_count", "caller_cancelling", "returned_value", "warning_count", "message")


def run_cell(fn) -> dict:
    try:
        payload = asyncio.run(fn())
        payload.setdefault("ok", True)
        return payload
    except BaseException as exc:                                # noqa: BLE001 - recorded
        return {"ok": False, "outcome": type(exc).__name__, "msg": str(exc)}


def fork_cell(cell: dict) -> dict:
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_fd)
        try:
            payload = run_cell(cell["fn"])
        except BaseException as exc:                            # noqa: BLE001 - recorded
            payload = {"ok": False, "outcome": type(exc).__name__, "msg": str(exc)}
        try:
            data = json.dumps(payload).encode()
        except TypeError:
            data = json.dumps({"ok": False, "outcome": "Unserializable"}).encode()
        os.write(write_fd, data)
        os.close(write_fd)
        os._exit(0)
    os.close(write_fd)
    chunks = []
    while True:
        chunk = os.read(read_fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    os.close(read_fd)
    os.waitpid(pid, 0)
    data = b"".join(chunks).decode()
    return json.loads(data) if data else {"ok": False, "outcome": "EmptyChild"}


def main() -> None:
    gc.collect()
    cells: dict[str, dict] = {}
    groups: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    all_identical = True
    for cell in CELLS:
        runs = [fork_cell(cell) for _ in range(RUNS_EACH)]
        first = runs[0]
        if not first.get("ok", True):
            raise SystemExit(f"cell {cell['name']} failed outside the harness: {first}")
        identical = sum(1 for run in runs
                        if all(run.get(key) == first.get(key) for key in SIGNATURE))
        elapsed = sorted(float(run["elapsed_ms"]) for run in runs if "elapsed_ms" in run)
        record = {
            "label": cell["label"], "group": cell["group"],
            "runs": RUNS_EACH, "identical_runs": identical,
        }
        for key in SIGNATURE:
            if key in first and key != "returned_value":
                record[key] = first[key]
        if "returned_value" in first:
            record["returned_value"] = str(first["returned_value"])
        if elapsed:
            record["elapsed_min_ms"] = elapsed[0]
            record["elapsed_max_ms"] = elapsed[-1]
        for key in ("request_at_ms", "after_request_ms"):
            seen = sorted(float(run[key]) for run in runs if key in run)
            if seen:
                record[f"{key[:-3]}_min_ms"] = seen[0]
                record[f"{key[:-3]}_max_ms"] = seen[-1]
        cells[cell["name"]] = record
        groups[cell["group"]] = groups.get(cell["group"], 0) + 1
        outcome = first.get("outcome", "?")
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        if identical != RUNS_EACH:
            all_identical = False
        print(f"{cell['name']:30s} {outcome:16s} {identical}/{RUNS_EACH}  "
              f"cancelled={record.get('cancelled')} cancelling={record.get('cancelling')}")
    meta = {
        "cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
        "groups": groups, "outcomes": outcomes, "all_identical": all_identical,
    }
    save("02_cells.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
