"""One reader method against one writer thread for 0.4 s; prints attempts, failures and sizes."""
from __future__ import annotations

import collections
import json
import sys
import threading
import time

KEYS = 2000
DURATION = 0.4
JSON_METHODS = ("json_dumps", "json_dumps_indent1", "json_dumps_default")
METHODS = ("for_loop", "list", "copy", "sorted", "json_dumps", "json_dumps_indent1",
           "json_dumps_default")


class Box:
    """A value json cannot serialize by itself, so the default= callback runs for it."""

    __slots__ = ("v",)

    def __init__(self, v: int) -> None:
        self.v = v


def box_to_int(obj: Box) -> int:
    return obj.v


def build(method: str) -> dict:
    if method == "json_dumps_default":
        return {f"k{i:05d}": Box(i) for i in range(KEYS)}
    return {f"k{i:05d}": i for i in range(KEYS)}


def writer_loop(stop: threading.Event, d: dict) -> None:
    queue = collections.deque(d.keys())
    n = 0
    while not stop.is_set():
        victim = queue.popleft()
        d.pop(victim, None)
        new = f"w{n:07d}"
        d[new] = n
        queue.append(new)
        n += 1


def attempt(method: str, d: dict):
    if method == "for_loop":
        count = 0
        for _ in d:
            count += 1
        return count
    if method == "list":
        return len(list(d))
    if method == "copy":
        return len(d.copy())
    if method == "sorted":
        return len(sorted(d))
    if method == "json_dumps":
        return json.dumps(d)
    if method == "json_dumps_indent1":
        return json.dumps(d, indent=1)
    if method == "json_dumps_default":
        return json.dumps(d, default=box_to_int)
    raise SystemExit(f"unknown method {method}")


def main() -> None:
    method, interval = sys.argv[1], float(sys.argv[2])
    sys.setswitchinterval(interval)
    d = build(method)
    stop = threading.Event()
    writer = threading.Thread(target=writer_loop, args=(stop, d), daemon=True)
    writer.start()
    attempts = 0
    failures = 0
    messages: dict[str, int] = {}
    smallest = None
    largest = None
    short = 0
    json_valid = 0
    json_invalid = 0
    json_keys_min = None
    json_keys_max = None
    began = time.monotonic()
    while time.monotonic() - began < DURATION:
        try:
            value = attempt(method, d)
            attempts += 1
            if method in JSON_METHODS:
                text = value
                try:
                    parsed = json.loads(text)
                    json_valid += 1
                    keys = len(parsed)
                    json_keys_min = keys if json_keys_min is None else min(json_keys_min, keys)
                    json_keys_max = keys if json_keys_max is None else max(json_keys_max, keys)
                except ValueError:
                    json_invalid += 1
                size = len(text)
            else:
                size = value
                if size < KEYS:
                    short += 1
            smallest = size if smallest is None else min(smallest, size)
            largest = size if largest is None else max(largest, size)
        except Exception as exc:                       # noqa: BLE001 - recorded
            failures += 1
            label = f"{type(exc).__name__}: {exc}"
            messages[label] = messages.get(label, 0) + 1
    elapsed = time.monotonic() - began
    stop.set()
    writer.join(timeout=5)
    print(json.dumps({
        "method": method, "interval": interval, "elapsed_s": round(elapsed, 3),
        "attempts": attempts, "failures": failures, "messages": messages,
        "size_min": smallest, "size_max": largest, "short": short,
        "json_valid": json_valid, "json_invalid": json_invalid,
        "json_keys_min": json_keys_min, "json_keys_max": json_keys_max,
        "final_len": len(d),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
