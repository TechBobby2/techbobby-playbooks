"""A fresh interpreter for the live TaskKeeper tests. Usage: python3 live_keeper_child.py MODE"""
from __future__ import annotations

import asyncio
import gc
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))
import taskguard as tg  # noqa: E402


def main() -> None:
    mode = sys.argv[1]
    contexts: list = []
    errors: list = []

    async def body():
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda loop, context: contexts.append(context.get("message")))

        async def ok():
            return 1

        async def boom(tag):
            raise ValueError(tag)

        if mode == "keeper":
            keeper = tg.TaskKeeper(on_error=lambda task, exc: errors.append(
                (task.get_name(), type(exc).__name__, str(exc))))
            keeper.spawn(ok(), name="ok")
            keeper.spawn(boom("a"), name="a")
            keeper.spawn(boom("b"), name="b")
            result = await keeper.drain()
            gc.collect()
            return {"mode": mode, "counts": keeper.counts, "errors": errors,
                    "drain": result, "contexts": contexts}
        if mode == "bare":
            asyncio.create_task(boom("bare"))
            await asyncio.sleep(0)
            gc.collect()
            return {"mode": mode, "contexts": contexts}
        raise SystemExit(f"unknown mode {mode}")

    print(json.dumps(asyncio.run(body())))
    gc.collect()


if __name__ == "__main__":
    main()
