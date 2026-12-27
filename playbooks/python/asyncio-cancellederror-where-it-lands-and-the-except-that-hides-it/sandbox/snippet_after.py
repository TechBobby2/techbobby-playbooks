"""A graceful shutdown that awaits a task it just cancelled: raises CancelledError."""

import asyncio


async def worker():
    try:
        await asyncio.sleep(30)
    finally:
        print("cleanup ran")


async def main():
    task = asyncio.create_task(worker())
    await asyncio.sleep(0.05)
    task.cancel()
    for r in await asyncio.gather(task, return_exceptions=True):
        if isinstance(r, Exception):
            raise r
    print("shutdown complete")


asyncio.run(main())
