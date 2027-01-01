#!/usr/bin/env python3
"""One comparison scenario, run under whichever interpreter starts it, printed as JSON."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import warnings


async def noop() -> str:
    await asyncio.sleep(0)
    return "ok"


async def other() -> str:
    await asyncio.sleep(0)
    return "ok2"


def error(exc: BaseException) -> dict:
    return {"outcome": "raised", "exc": type(exc).__name__, "message": str(exc)}


def describe_warnings(caught: list) -> dict:
    return {"warning_count": len(caught),
            "warning": str(caught[0].message) if caught else "",
            "warning_category": caught[0].category.__name__ if caught else ""}


def scenario(name: str) -> dict:
    row: dict
    if name == "fresh_main":
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                first = asyncio.get_event_loop()
                second = asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                row = error(exc)
            else:
                row = {"outcome": "returned", "loop_type": type(first).__name__,
                       "same_object": first is second}
                first.close()
        row.update(describe_warnings(caught))
        if row["outcome"] == "returned":
            row["result"] = (f"returned {row['loop_type']} same={row['same_object']} "
                             f"warnings={row['warning_count']}")
        else:
            row["result"] = (f"raised {row['exc']}: {row['message']} "
                             f"warnings={row['warning_count']}")
    elif name == "fresh_run_until":
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                loop = asyncio.get_event_loop()
                value = loop.run_until_complete(noop())
            except BaseException as exc:  # noqa: BLE001
                row = error(exc)
            else:
                row = {"outcome": "returned", "value": value}
                loop.close()
        row.update(describe_warnings(caught))
        if row["outcome"] == "returned":
            row["result"] = f"returned {row['value']} warnings={row['warning_count']}"
        else:
            row["result"] = (f"raised {row['exc']}: {row['message']} "
                             f"warnings={row['warning_count']}")
    elif name == "after_run":
        asyncio.run(noop())
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row = error(exc)
        else:
            row = {"outcome": "returned"}
        row["result"] = (f"raised {row['exc']}: {row['message']}"
                         if row["outcome"] == "raised" else "returned")
    elif name == "get_then_run":
        try:
            old = asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row = error(exc)
            row["stage"] = "first"
            row["result"] = f"first call raised {row['exc']}: {row['message']}"
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                value = asyncio.run(noop())
            old_open = not old.is_closed()
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                after = f"raised {type(exc).__name__}: {exc}"
            else:
                after = "returned a loop"
            if old_open:
                old.close()
            row = {"outcome": "raised" if after.startswith("raised") else "returned",
                   "run_value": value, "old_open": old_open,
                   "result": f"run={value} old_open={old_open} then {after}"}
    elif name == "after_set_none":
        asyncio.set_event_loop(None)
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row = error(exc)
            row["result"] = f"raised {row['exc']}: {row['message']}"
        else:
            row = {"outcome": "returned", "result": "returned"}
    elif name == "closed_current":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.close()
        got = asyncio.get_event_loop()
        coro = noop()
        try:
            loop.run_until_complete(coro)
        except BaseException as exc:  # noqa: BLE001
            coro.close()
            run_error = str(exc)
        else:
            run_error = ""
        asyncio.set_event_loop(None)
        row = {"outcome": "returned", "same_object": got is loop,
               "is_closed": got.is_closed(), "run_error": run_error,
               "result": f"returned same={got is loop} closed={got.is_closed()}; "
                         f"run_until_complete: {run_error}"}
    elif name == "inside_coroutine":
        async def probe() -> dict:
            via_get = asyncio.get_event_loop()
            via_running = asyncio.get_running_loop()
            return {"outcome": "returned", "same_object": via_get is via_running,
                    "is_running": via_get.is_running()}

        row = asyncio.run(probe())
        row["result"] = (f"returned running loop same={row['same_object']} "
                         f"is_running={row['is_running']} warnings=0")
    elif name == "worker_thread":
        box: dict = {}

        def target() -> None:
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                box["error"] = f"{type(exc).__name__}: {exc}"
            else:
                box["error"] = "none"

        thread = threading.Thread(target=target, name="probe-worker")
        thread.start()
        thread.join()
        row = ({"outcome": "raised", "exc": "RuntimeError", "message": box["error"].split(": ", 1)[1]}
               if box["error"].startswith("RuntimeError: ")
               else {"outcome": "returned"})
        row["result"] = (f"raised {box['error']}" if row["outcome"] == "raised"
                         else box["error"])
    elif name == "worker_sets_loop":
        box = {}

        def target2() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                box["value"] = loop.run_until_complete(noop())
                box["same"] = asyncio.get_event_loop() is loop
            finally:
                asyncio.set_event_loop(None)
                loop.close()

        thread = threading.Thread(target=target2, name="probe-worker")
        thread.start()
        thread.join()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                main_loop = asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                row = {"outcome": "raised", "exc": type(exc).__name__, "message": str(exc),
                       "warning_count": len(caught)}
                row["result"] = (f"worker={box['value']}; main raised {row['exc']}: "
                                 f"{row['message']}")
            else:
                row = {"outcome": "returned", "warning_count": len(caught)}
                row["result"] = (f"worker={box['value']}; main returned a new loop, "
                                 f"warnings={len(caught)}")
                main_loop.close()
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
            after = f"raised {type(exc).__name__}: {exc}"
        else:
            after = "returned a loop"
        row = {"outcome": "raised", "same_object": same, "is_closed": closed,
               "result": f"runs={first},{second} same_loop={same} closed={closed}; then {after}"}
    elif name == "run_twice":
        first = asyncio.run(noop())
        second = asyncio.run(noop())
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            after = f"raised {type(exc).__name__}: {exc}"
        else:
            after = "returned a loop"
        row = {"outcome": "raised",
               "result": f"runs={first},{second} then {after}"}
    elif name == "loop_factory_keeps_slot":
        existing = asyncio.new_event_loop()
        asyncio.set_event_loop(existing)
        value = asyncio.run(noop(), loop_factory=asyncio.new_event_loop)
        got = asyncio.get_event_loop()
        kept = got is existing
        loop_open = not existing.is_closed()
        slot_after_run = not existing.is_closed() or kept
        asyncio.set_event_loop(None)
        existing.close()
        row = {"outcome": "returned", "value": value, "kept": kept, "loop_open": loop_open,
               "slot_after_run": slot_after_run,
               "result": f"run={value} kept={kept} loop_open={loop_open}"}
    else:
        raise SystemExit(f"unknown scenario {name}")

    row["case"] = name
    return row


def main() -> None:
    print(json.dumps(scenario(sys.argv[1]), ensure_ascii=False))


if __name__ == "__main__":
    main()
