import asyncio


async def fetch():
    await asyncio.sleep(0.01)
    return "pong"


def second_call():
    return asyncio.run(fetch())


def main():
    print("first:", asyncio.run(fetch()))
    print("second:", second_call())


if __name__ == "__main__":
    main()
