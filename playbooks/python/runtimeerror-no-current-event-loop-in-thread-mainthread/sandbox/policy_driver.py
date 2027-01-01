#!/usr/bin/env python3
"""Experiment B driver: the policy's thread-local slot across state changes, one scenario per run."""
from __future__ import annotations

import asyncio
import json
import sys
import warnings


async def noop() -> str:
    await asyncio.sleep(0)
    return "ok"


async def other() -> str:
    await asyncio.sleep(0)
    return "ok2"


def error_text(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def scenario(name: str) -> dict:
    row: dict = {"case": name}
    if name == "first_call_warns_once":
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            first = asyncio.get_event_loop()
            second = asyncio.get_event_loop()
            third = asyncio.get_event_loop()
        row.update(outcome="returned", same_object=first is second is third,
                   warning_count=len(caught),
                   warning=str(caught[0].message) if caught else "",
                   warning_category=caught[0].category.__name__ if caught else "",
                   result=f"returned same-object={first is second is third} "
                          f"warnings={len(caught)} "
                          f"{caught[0].category.__name__ if caught else ''}: "
                          f"{caught[0].message if caught else ''}")
        first.close()
    elif name == "run_then_get":
        value = asyncio.run(noop())
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row.update(outcome="raised", exc=type(exc).__name__, message=str(exc),
                       run_value=value,
                       result=f"run={value} raised {type(exc).__name__}: {exc}")
        else:
            row.update(outcome="returned", result=f"run={value} returned a loop")
    elif name == "get_then_run_orphan":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            old = asyncio.get_event_loop()
        value = asyncio.run(noop())
        old_open = not old.is_closed()
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row.update(outcome="raised", exc=type(exc).__name__, message=str(exc),
                       run_value=value, old_open=old_open,
                       result=f"run={value} old_open={old_open} then raised "
                              f"{type(exc).__name__}: {exc}")
        else:
            row.update(outcome="returned", old_open=old_open,
                       result=f"run={value} old_open={old_open} then returned a loop")
        if not old.is_closed():
            old.close()
    elif name == "closed_run_error":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.close()
        got = asyncio.get_event_loop()
        coro = noop()
        try:
            loop.run_until_complete(coro)
        except BaseException as exc:  # noqa: BLE001
            coro.close()
            row.update(outcome="returned", exc=type(exc).__name__, message=str(exc),
                       is_closed=got.is_closed(), same_object=got is loop,
                       result=f"get_event_loop returned same={got is loop} "
                              f"closed={got.is_closed()}; run_until_complete raised "
                              f"{type(exc).__name__}: {exc}")
        else:
            row.update(outcome="returned", result="unexpected success")
    elif name == "set_none_then_get":
        asyncio.set_event_loop(None)
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row.update(outcome="raised", exc=type(exc).__name__, message=str(exc),
                       result=f"raised {type(exc).__name__}: {exc}")
        else:
            row.update(outcome="returned", result="returned a loop")
    elif name == "nested_run":
        async def inner() -> str:
            try:
                asyncio.run(noop())
            except BaseException as exc:  # noqa: BLE001
                return f"{type(exc).__name__}: {exc}"
            return "no error"

        try:
            text = asyncio.run(inner())
        except BaseException as exc:  # noqa: BLE001
            text = f"outer {type(exc).__name__}: {exc}"
        row.update(outcome="returned", result=f"inner raised {text}")
        if text.startswith("RuntimeError: "):
            row.update(exc="RuntimeError", message=text.split("RuntimeError: ", 1)[1])
    elif name == "runner_two_runs":
        with asyncio.Runner() as runner:
            first = runner.run(noop())
            loop = runner.get_loop()
            second = runner.run(other())
            same = runner.get_loop() is loop
        closed = loop.is_closed()
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            after = f"{type(exc).__name__}: {exc}"
        else:
            after = "returned a loop"
        row.update(outcome="returned", exc="RuntimeError", message=after,
                   same_object=same, is_closed=closed,
                   result=f"values={first},{second} same_loop={same} after={after} "
                          f"closed={closed}")
    elif name == "run_twice":
        first = asyncio.run(noop())
        second = asyncio.run(noop())
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row.update(outcome="returned", exc=type(exc).__name__, message=str(exc),
                       result=f"runs={first},{second} then raised {type(exc).__name__}: {exc}")
        else:
            row.update(outcome="returned", result=f"runs={first},{second} then returned a loop")
    else:
        raise SystemExit(f"unknown scenario {name}")
    return row


def main() -> None:
    print(json.dumps(scenario(sys.argv[1]), ensure_ascii=False))


if __name__ == "__main__":
    main()
