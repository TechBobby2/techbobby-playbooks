"""One pending-task referrer inspection in a fresh interpreter. Usage: pending_case.py CELL

queue_cycle   a task whose coroutine made its own Queue() and awaits queue.get()
sleep_timer   a task awaiting asyncio.sleep(10), whose TimerHandle the loop holds

Prints one JSON line: which object directly refers to the task, which objects refer to
the Future the task waits on, whether the waiter sits in the queue's _getters deque or in
a TimerHandle in the loop's _scheduled heap, and whether the task survives a gc.collect()
after the inspection drops its own references.
"""
from __future__ import annotations

import asyncio
import gc
import json
import sys
import types
import weakref

THIS = __file__.rsplit("/", 1)[-1]


async def qworker():
    queue = asyncio.Queue()
    await queue.get()


def is_probe_local(obj) -> bool:
    if isinstance(obj, types.CoroutineType) or isinstance(obj, types.FrameType):
        code = obj.cr_code if isinstance(obj, types.CoroutineType) else obj.f_code
        return code.co_filename.rsplit("/", 1)[-1] == THIS
    return False


def direct_referrers(task, tasks) -> tuple[list[str], list[str]]:
    kinds, names = [], []
    for ref in gc.get_referrers(task):
        if ref is tasks or is_probe_local(ref):
            continue
        kinds.append(type(ref).__name__)
        names.append(getattr(ref, "__name__", "") or type(ref).__name__)
    return sorted(kinds), sorted(names)


def future_referrers(task, fut) -> list[str]:
    out = []
    for ref in gc.get_referrers(fut):
        if ref is task or is_probe_local(ref) or isinstance(ref, tuple):
            continue
        out.append(type(ref).__name__)
    return sorted(out)


def callback_self_is_task(task, fut) -> bool:
    for item in fut._callbacks or ():
        parts = item if isinstance(item, tuple) else (item,)
        for part in parts:
            if getattr(part, "__self__", None) is task:
                return True
    return False


def waiter_from_queue(task, fut) -> bool:
    coro = task.get_coro()
    queue = coro.cr_frame.f_locals.get("queue")
    if queue is None:
        return False
    for item in queue._getters:
        if item is fut:
            return True
    return False


def heap_handles_for(loop, fut) -> list[str]:
    out = []
    for handle in loop._scheduled:
        for arg in getattr(handle, "_args", ()):
            if arg is fut:
                out.append(type(handle).__name__)
                break
    return out


def ready_handles_for(loop, fut) -> int:
    count = 0
    for handle in loop._ready:
        for arg in getattr(handle, "_args", ()):
            if arg is fut:
                count += 1
                break
    return count


async def scenario(cell: str) -> dict:
    loop = asyncio.get_running_loop()
    contexts = []
    loop.set_exception_handler(lambda loop, ctx: contexts.append(ctx.get("message")))
    if cell == "queue_cycle":
        asyncio.create_task(qworker())
        await asyncio.sleep(0.01)
    elif cell == "sleep_timer":
        asyncio.create_task(asyncio.sleep(10))
        await asyncio.sleep(0.01)
    else:
        raise SystemExit(f"unknown cell {cell}")
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    task = tasks[0]
    kind = "queue" if cell == "queue_cycle" else "sleep"
    fut = task._fut_waiter
    assert fut is not None
    direct_kinds, direct_names = direct_referrers(task, tasks)
    fut_refs = future_referrers(task, fut)
    cb_self_task = callback_self_is_task(task, fut)
    getters = waiter_from_queue(task, fut) if kind == "queue" else False
    heap_handles = heap_handles_for(loop, fut)
    ready_handles = ready_handles_for(loop, fut)
    waiter_kind = type(fut).__name__
    scheduled_handles = len(loop._scheduled)
    ref = weakref.ref(task)
    del tasks, task, fut
    collected = gc.collect()
    alive_after_gc = ref() is not None
    if kind == "sleep" and alive_after_gc:
        for t in asyncio.all_tasks():
            if t is not asyncio.current_task():
                t.cancel()
        await asyncio.sleep(0)
    return {
        "cell": cell,
        "direct_referrer_kinds": direct_kinds,
        "direct_referrer_names": direct_names,
        "future_referrer_kinds": fut_refs,
        "callback_self_is_task": cb_self_task,
        "waiter_kind": waiter_kind,
        "held_by_getters": getters,
        "held_by_loop_heap": bool(heap_handles),
        "heap_handle_kind": heap_handles[0] if heap_handles else None,
        "ready_handles": ready_handles,
        "scheduled_handles": scheduled_handles,
        "alive_after_del_and_gc": alive_after_gc,
        "collected": collected,
        "contexts": contexts,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(scenario(sys.argv[1])), ensure_ascii=False))
