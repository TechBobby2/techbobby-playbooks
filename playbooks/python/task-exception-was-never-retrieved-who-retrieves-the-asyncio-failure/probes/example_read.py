import asyncio


async def fail():
    raise ValueError("boom")


async def main():
    task = asyncio.create_task(fail())
    try:
        await task
    except ValueError as exc:
        print("handled:", exc)


asyncio.run(main())
