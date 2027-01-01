import asyncio


async def fetch():
    await asyncio.sleep(0.01)
    return "pong"


def main():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        print("explicit:", loop.run_until_complete(fetch()))
    finally:
        asyncio.set_event_loop(None)
        loop.close()


if __name__ == "__main__":
    main()
