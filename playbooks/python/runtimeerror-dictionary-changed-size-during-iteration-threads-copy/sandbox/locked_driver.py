"""One writer on a LockedDict against a snapshot() reader, 0.4 s: two locked calls or one."""
from __future__ import annotations

import collections
import json
import pathlib
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dictloop  # noqa: E402

KEYS = 2000
DURATION = 0.4


def build() -> dictloop.LockedDict:
    return dictloop.LockedDict({f"k{i:05d}": i for i in range(KEYS)})


def writer_split(locked: dictloop.LockedDict, stop: threading.Event, queue: collections.deque,
                 steps: list[int]) -> None:
    n = 0
    while not stop.is_set():
        old = queue.popleft()
        locked.delete(old)                  # one lock hold, then the lock is free again
        new = f"w{n:07d}"
        locked.set(new, n)                  # a second lock hold
        queue.append(new)
        n += 1
    steps.append(n)


def writer_atomic(locked: dictloop.LockedDict, stop: threading.Event,
                  queue: collections.deque, steps: list[int]) -> None:
    n = 0
    while not stop.is_set():
        old = queue.popleft()
        new = f"w{n:07d}"
        locked.swap(old, new, n)            # one lock hold covers the delete and the insert
        queue.append(new)
        n += 1
    steps.append(n)


def writer_batch(locked: dictloop.LockedDict, stop: threading.Event,
                 queue: collections.deque, steps: list[int]) -> None:
    n = 0
    while not stop.is_set():
        old = queue.popleft()
        new = f"w{n:07d}"

        def step(data: dict, old: str = old, new: str = new, n: int = n) -> None:
            del data[old]
            data[new] = n

        locked.mutate(step)                 # one lock hold for the whole callback
        queue.append(new)
        n += 1
    steps.append(n)


WRITERS = {"split": writer_split, "atomic": writer_atomic, "batch": writer_batch}


def main() -> None:
    mode, interval = sys.argv[1], float(sys.argv[2])
    sys.setswitchinterval(interval)
    locked = build()
    queue = collections.deque(f"k{i:05d}" for i in range(KEYS))
    stop = threading.Event()
    steps: list[int] = []
    writer = threading.Thread(target=WRITERS[mode], args=(locked, stop, queue, steps),
                              daemon=True)
    writer.start()
    lens: collections.Counter[int] = collections.Counter()
    errors: list[str] = []
    snapshots = 0
    began = time.monotonic()
    while time.monotonic() - began < DURATION:
        try:
            snap = locked.snapshot()
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(f"{type(exc).__name__}: {exc}")
            continue
        snapshots += 1
        lens[len(snap)] += 1
    elapsed = time.monotonic() - began
    stop.set()
    writer.join(timeout=5)
    print(json.dumps({
        "mode": mode, "interval": interval, "elapsed_s": round(elapsed, 3),
        "snapshots": snapshots, "len_min": min(lens), "len_max": max(lens),
        "len_2000": lens.get(KEYS, 0),
        "len_1999": lens.get(KEYS - 1, 0),
        "not_2000": sum(count for size, count in lens.items() if size != KEYS),
        "lens": {str(size): count for size, count in sorted(lens.items())[:8]},
        "writer_steps": steps[0] if steps else 0,
        "final_len": len(locked),
        "errors": errors[:3], "error_count": len(errors),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
