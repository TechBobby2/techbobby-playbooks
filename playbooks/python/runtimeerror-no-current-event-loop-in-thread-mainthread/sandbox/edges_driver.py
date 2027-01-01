#!/usr/bin/env python3
"""Edge cases around the loop slot, one per fresh interpreter, printed as JSON."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import warnings


async def noop() -> str:
    await asyncio.sleep(0)
    return "pong"


def err(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def case(name: str) -> str:
    if name == "warn_as_error":
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                return err(exc)
        return "returned"
    if name == "warn_category":
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            loop = asyncio.get_event_loop()
        category = caught[0].category if caught else None
        loop.close()
        return (f"{category.__name__ if category else 'none'} "
                f"exact={category is DeprecationWarning}")
    if name == "runtime_hierarchy":
        return (f"Exception={issubclass(RuntimeError, Exception)} "
                f"OSError={issubclass(RuntimeError, OSError)}")
    if name == "already_running":
        async def inner() -> str:
            loop = asyncio.get_running_loop()
            coro = noop()
            try:
                loop.run_until_complete(coro)
            except BaseException as exc:  # noqa: BLE001
                coro.close()
                return err(exc)
            return "returned"

        return asyncio.run(inner())
    if name == "another_loop_running":
        async def inner() -> str:
            other = asyncio.new_event_loop()
            coro = noop()
            try:
                other.run_until_complete(coro)
            except BaseException as exc:  # noqa: BLE001
                coro.close()
                return err(exc)
            finally:
                other.close()
            return "returned"

        return asyncio.run(inner())
    if name == "close_running":
        async def inner() -> str:
            loop = asyncio.get_running_loop()
            try:
                loop.close()
            except BaseException as exc:  # noqa: BLE001
                return err(exc)
            return "closed"

        return asyncio.run(inner())
    if name == "close_twice":
        loop = asyncio.new_event_loop()
        loop.close()
        try:
            loop.close()
        except BaseException as exc:  # noqa: BLE001
            return f"closed={loop.is_closed()} second={err(exc)}"
        return f"closed={loop.is_closed()} second=ok"
    if name == "set_bad_type":
        try:
            asyncio.set_event_loop("x")
        except BaseException as exc:  # noqa: BLE001
            return err(exc)
        return "returned"
    if name == "set_none_fresh":
        asyncio.set_event_loop(None)
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            return err(exc)
        return "returned"
    if name == "closed_current":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.close()
        got = asyncio.get_event_loop()
        coro = noop()
        try:
            loop.run_until_complete(coro)
        except BaseException as exc:  # noqa: BLE001
            coro.close()
            return f"returned closed={got.is_closed()} run={err(exc)}"
        return "returned"
    if name == "runner_closed_run":
        with asyncio.Runner():
            pass
        return "closed"
    if name == "runner_run_after_close":
        with asyncio.Runner() as runner:
            pass
        coro = noop()
        try:
            runner.run(coro)
        except BaseException as exc:  # noqa: BLE001
            coro.close()
            return err(exc)
        return "returned"
    if name == "loop_factory":
        value = asyncio.run(noop(), loop_factory=asyncio.new_event_loop)
        return f"loop_factory={value}"
    if name == "run_non_coroutine":
        try:
            asyncio.run(123)  # type: ignore[arg-type]
        except BaseException as exc:  # noqa: BLE001
            return err(exc)
        return "returned"
    if name == "thread_name_spaces":
        box = {}

        def target() -> None:
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                box["text"] = err(exc)

        thread = threading.Thread(target=target, name="a b")
        thread.start()
        thread.join()
        return box["text"]
    if name == "main_thread_name":
        current = threading.current_thread()
        return (f"{current.name} main="
                f"{current is threading.main_thread()} daemon={current.daemon}")
    if name == "get_running_loop_outside":
        try:
            asyncio.get_running_loop()
        except BaseException as exc:  # noqa: BLE001
            return err(exc)
        return "returned"
    if name == "runner_get_loop_lazy":
        with asyncio.Runner() as runner:
            loop = runner.get_loop()
            same = asyncio.get_event_loop() is loop
        return f"same={same} closed_after={loop.is_closed()}"
    raise SystemExit(f"unknown case {name}")


def main() -> None:
    name = sys.argv[1]
    print(json.dumps({"case": name, "result": case(name)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
