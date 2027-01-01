#!/usr/bin/env python3
"""Experiment C driver: worker threads and the loop they do not share, one scenario per run."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sys
import threading


async def noop() -> str:
    await asyncio.sleep(0)
    return "ok"


def err(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def scenario(name: str) -> dict:
    row: dict = {"case": name}
    if name == "worker_get":
        box: dict = {}

        def target() -> None:
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                box["error"] = err(exc)
            else:
                box["error"] = "none"

        thread = threading.Thread(target=target, name="worker-a")
        thread.start()
        thread.join()
        row.update(outcome="raised", exc="RuntimeError", thread="worker-a",
                   message=box["error"].split(": ", 1)[1] if ": " in box["error"] else "",
                   result=f"raised {box['error']}")
    elif name == "two_workers":
        messages: dict = {}

        def make(thread_name: str):
            def target() -> None:
                try:
                    asyncio.get_event_loop()
                except BaseException as exc:  # noqa: BLE001
                    messages[thread_name] = str(exc)
                else:
                    messages[thread_name] = "none"

            return target

        threads = [threading.Thread(target=make(label), name=label)
                   for label in ("worker-a", "worker-b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        row.update(outcome="raised", exc="RuntimeError", thread="worker-a, worker-b",
                   message=messages["worker-a"], message_b=messages["worker-b"],
                   result=f"worker-a: {messages['worker-a']} | worker-b: {messages['worker-b']}")
    elif name == "worker_own_loop":
        asyncio.run(noop())
        box = {}

        def target() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                box["value"] = loop.run_until_complete(noop())
                box["same"] = asyncio.get_event_loop() is loop
            finally:
                asyncio.set_event_loop(None)
                loop.close()

        thread = threading.Thread(target=target, name="worker-a")
        thread.start()
        thread.join()
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            after = err(exc)
        else:
            after = "returned"
        row.update(outcome="returned", same_object=box["same"], message=after,
                   result=f"worker={box['value']} worker_same={box['same']} main_after={after}")
    elif name == "worker_asyncio_run":
        main_value = asyncio.run(noop())
        box = {}

        def target() -> None:
            box["value"] = asyncio.run(noop())

        thread = threading.Thread(target=target, name="worker-a")
        thread.start()
        thread.join()
        try:
            asyncio.get_event_loop()
        except BaseException as exc:  # noqa: BLE001
            after = err(exc)
        else:
            after = "returned"
        row.update(outcome="returned", message=after,
                   result=f"main={main_value} worker={box['value']} main_after={after}")
    elif name == "threadpool_worker":
        def probe() -> str:
            try:
                asyncio.get_event_loop()
            except BaseException as exc:  # noqa: BLE001
                return err(exc)
            return "returned"

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            text = pool.submit(probe).result()
        row.update(outcome="raised", exc="RuntimeError", thread="ThreadPoolExecutor-0_0",
                   message=text.split(": ", 1)[1] if ": " in text else "",
                   result=f"raised {text}")
    elif name == "to_thread_worker":
        async def probe_inside() -> str:
            def blocking() -> str:
                try:
                    asyncio.get_event_loop()
                except BaseException as exc:  # noqa: BLE001
                    return err(exc)
                return "returned"

            return await asyncio.to_thread(blocking)

        text = asyncio.run(probe_inside())
        row.update(outcome="raised", exc="RuntimeError", thread="asyncio_0",
                   message=text.split(": ", 1)[1] if ": " in text else "",
                   result=f"raised {text}")
    elif name == "two_loops_isolated":
        box = {}

        def make(label: str):
            def target() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    box[label] = asyncio.get_event_loop() is loop
                    box[label + "_value"] = loop.run_until_complete(noop())
                finally:
                    asyncio.set_event_loop(None)
                    loop.close()

            return target

        threads = [threading.Thread(target=make(label), name=label)
                   for label in ("worker-a", "worker-b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        row.update(outcome="returned", same_object=box["worker-a"] and box["worker-b"],
                   result=f"a_own={box['worker-a']} b_own={box['worker-b']} "
                          f"a={box['worker-a_value']} b={box['worker-b_value']}")
    else:
        raise SystemExit(f"unknown scenario {name}")
    return row


def main() -> None:
    print(json.dumps(scenario(sys.argv[1]), ensure_ascii=False))


if __name__ == "__main__":
    main()
