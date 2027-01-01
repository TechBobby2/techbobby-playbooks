import asyncio


async def fetch():
    await asyncio.sleep(0.01)
    return "pong"


def main():
    with asyncio.Runner() as runner:
        first = runner.run(fetch())
        second = runner.run(fetch())
        same = runner.get_loop() is runner.get_loop()
    print("first:", first)
    print("second:", second)
    print("same_loop:", same)


if __name__ == "__main__":
    main()
