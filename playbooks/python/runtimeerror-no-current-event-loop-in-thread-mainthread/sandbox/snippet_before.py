import asyncio


async def fetch():
    await asyncio.sleep(0.01)
    return "pong"


def second_call():
    return asyncio.get_event_loop().run_until_complete(fetch())


def main():
    print("first:", asyncio.run(fetch()))
    print("second:", second_call())


if __name__ == "__main__":
    main()
