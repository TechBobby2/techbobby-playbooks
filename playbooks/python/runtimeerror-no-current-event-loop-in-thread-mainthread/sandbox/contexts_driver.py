#!/usr/bin/env python3
"""Experiment A driver: one scenario per fresh child interpreter, printed as JSON."""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import warnings


async def noop() -> str:
    await asyncio.sleep(0)
    return "ok"


def describe_error(exc: BaseException) -> dict:
    return {"outcome": "raised", "exc": type(exc).__name__, "message": str(exc),
            "same_object": False, "is_closed": False, "is_running": False,
            "warning": "", "warning_category": "", "warning_count": 0,
            "thread": "", "detail": ""}


def result_line(row: dict) -> str:
    if row["outcome"] == "raised":
        return f"raised {row['exc']}: {row['message']}"
    text = "returned"
    if row.get("loop_type"):
        text += " " + row["loop_type"]
    if row.get("same_object") is not None:
        text += " same-object=" + ("True" if row["same_object"] else "False")
    if row.get("is_closed") is not None:
        text += " closed=" + ("True" if row["is_closed"] else "False")
    if row.get("warning"):
        text += f" warning={row['warning_category']}: {row['warning']}"
    if row.get("detail"):
        text += " " + row["detail"]
    return text


def scenario(name: str) -> dict:
    row: dict = {}
    if name == "fresh_main":
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            first = asyncio.get_event_loop()
            second = asyncio.get_event_loop()
        row = {"outcome": "returned", "loop_type": type(first).__name__,
               "same_object": first is second, "is_closed": first.is_closed(),
               "is_running": first.is_running(),
               "warning": str(caught[0].message) if caught else "",
               "warning_category": caught[0].category.__name__ if caught else "",
               "warning_count": len(caught),
               "detail": f"calls=2 warnings={len(caught)}"}
        first.close()
    elif name == "after_run":
        value = asyncio.run(noop())
        try:
            got = asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001 - recorded
            row = describe_error(exc)
        else:
            row = {"outcome": "returned", "loop_type": type(got).__name__,
                   "same_object": True, "is_closed": got.is_closed(), "is_running": False,
                   "warning": "", "warning_category": "", "warning_count": 0,
                   "detail": ""}
        row["run_value"] = value
    elif name == "after_set_none":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            created = asyncio.get_event_loop()
        created.close()
        asyncio.set_event_loop(None)
        try:
            got = asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row = describe_error(exc)
        else:
            row = {"outcome": "returned", "loop_type": type(got).__name__,
                   "same_object": True, "is_closed": got.is_closed(), "is_running": False,
                   "warning": "", "warning_category": "", "warning_count": 0,
                   "detail": ""}
    elif name == "closed_current":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.close()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            got = asyncio.get_event_loop()
        coro = noop()
        try:
            loop.run_until_complete(coro)
            run_error = ""
        except RuntimeError as exc:
            coro.close()
            run_error = str(exc)
        row = {"outcome": "returned", "loop_type": type(got).__name__,
               "same_object": got is loop, "is_closed": got.is_closed(),
               "is_running": got.is_running(),
               "warning": str(caught[0].message) if caught else "",
               "warning_category": caught[0].category.__name__ if caught else "",
               "warning_count": len(caught),
               "detail": f"run_until_complete={run_error!r}"}
    elif name == "inside_coroutine":
        async def probe() -> dict:
            via_get = asyncio.get_event_loop()
            via_running = asyncio.get_running_loop()
            return {"outcome": "returned", "loop_type": type(via_get).__name__,
                    "same_object": via_get is via_running, "is_closed": via_get.is_closed(),
                    "is_running": via_get.is_running(), "warning": "",
                    "warning_category": "", "warning_count": 0, "detail": ""}

        row = asyncio.run(probe())
    elif name == "worker_thread":
        box: dict = {}

        def target() -> None:
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                box["error"] = (type(exc).__name__, str(exc))
            else:
                box["error"] = ("none", "")

        thread = threading.Thread(target=target, name="probe-worker")
        thread.start()
        thread.join()
        row = describe_error(RuntimeError(box["error"][1])) if box["error"][0] == "RuntimeError" \
            else {"outcome": "returned"}
        row["thread"] = "probe-worker"
    elif name == "worker_with_loop":
        box = {}

        def target() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                value = loop.run_until_complete(noop())
                same = asyncio.get_event_loop() is loop
            finally:
                asyncio.set_event_loop(None)
                loop.close()
            box["value"] = value
            box["same"] = same
            box["loop_id"] = id(loop)

        thread = threading.Thread(target=target, name="probe-worker")
        thread.start()
        thread.join()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            main_loop = asyncio.get_event_loop()
        row = {"outcome": "returned", "loop_type": type(main_loop).__name__,
               "same_object": False, "is_closed": main_loop.is_closed(),
               "is_running": main_loop.is_running(),
               "warning": str(caught[0].message) if caught else "",
               "warning_category": caught[0].category.__name__ if caught else "",
               "warning_count": len(caught),
               "detail": f"worker={box['value']} worker_same={box['same']} "
                         f"main_warnings={len(caught)}"}
        main_loop.close()
    elif name == "worker_sets_loop":
        box = {}

        def target() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                box["value"] = loop.run_until_complete(noop())
            finally:
                asyncio.set_event_loop(None)
                loop.close()

        value = asyncio.run(noop())
        thread = threading.Thread(target=target, name="probe-worker")
        thread.start()
        thread.join()
        try:
            got = asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            row = describe_error(exc)
        else:
            row = {"outcome": "returned", "loop_type": type(got).__name__,
                   "same_object": True, "is_closed": got.is_closed(), "is_running": False,
                   "warning": "", "warning_category": "", "warning_count": 0,
                   "detail": ""}
            got.close()
        row["detail"] = f"main_run={value} worker={box['value']}"
    else:
        raise SystemExit(f"unknown scenario {name}")
    row["case"] = name
    row["result"] = result_line(row)
    return row


def main() -> None:
    print(json.dumps(scenario(sys.argv[1]), ensure_ascii=False))


if __name__ == "__main__":
    main()
