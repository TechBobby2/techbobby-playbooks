import asyncio
import threading


async def fetch():
    await asyncio.sleep(0.01)
    return "pong"


def run_in_thread(name="worker-1"):
    box = {}

    def target():
        try:
            box["value"] = asyncio.run(fetch())
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=target, name=name)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


def main():
    print("main:", asyncio.run(fetch()))
    print("worker:", run_in_thread("worker-1"))


if __name__ == "__main__":
    main()
