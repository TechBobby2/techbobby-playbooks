import asyncio

import taskguard


async def fetch(name):
    await asyncio.sleep(0.01)
    if name == "orders":
        raise ConnectionError("upstream closed")


async def main():
    keeper = taskguard.TaskKeeper(on_error=taskguard.report_task_error)
    keeper.spawn(fetch("orders"), name="orders")
    keeper.spawn(fetch("invoices"), name="invoices")
    print("pending before drain:", keeper.pending)
    print("drain:", await keeper.drain(timeout=5.0))


asyncio.run(main())
