"""Run one container x one mutation during iteration and print the outcome as JSON."""
from __future__ import annotations

import collections
import json
import sys

MAX_VISITS = 100


def build(container: str):
    if container == "dict":
        return {"k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4}
    if container == "defaultdict":
        return collections.defaultdict(int, {"k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4})
    if container == "OrderedDict":
        return collections.OrderedDict([("k0", 0), ("k1", 1), ("k2", 2), ("k3", 3), ("k4", 4)])
    if container == "set":
        return {"v0", "v1", "v2", "v3", "v4"}
    if container == "list":
        return [0, 1, 2, 3, 4]
    if container == "deque":
        return collections.deque([0, 1, 2, 3, 4])
    raise SystemExit(f"unknown container {container}")


def apply(container: str, mutation: str, c, item, index: int, visits: int) -> None:
    if container in ("dict", "defaultdict", "OrderedDict"):
        if mutation == "add":
            c[f"n{visits}"] = 1
        elif mutation == "delete":
            del c[item]
        elif mutation == "setvalue":
            c[item] = str(c[item]) + "!"
        elif mutation == "swap":
            del c[item]
            c[f"n{visits}"] = 1
        elif mutation == "pop_last":
            del c[next(reversed(c))]
    elif container == "set":
        if mutation == "add":
            c.add(f"n{visits}")
        elif mutation == "delete":
            c.remove(item)
        elif mutation == "swap":
            c.remove(item)
            c.add(f"n{visits}")
        elif mutation == "pop_last":
            c.pop()
    else:  # list or deque
        if mutation == "add":
            c.append(f"n{visits}")
        elif mutation == "delete":
            c.remove(item)
        elif mutation == "setvalue":
            c[index] = c[index] + 1000
        elif mutation == "swap":
            c.remove(item)
            c.append(f"n{visits}")
        elif mutation == "pop_last":
            c.pop()


def describe(c, container: str) -> str:
    if container == "set":
        return "{" + ", ".join(sorted(str(x) for x in c)[:8]) + "}"
    return repr(c if container in ("list", "deque") else dict(c))[:120]


def main() -> None:
    container, mutation = sys.argv[1], sys.argv[2]
    c = build(container)
    initial_len = len(c)
    visits = 0
    capped = False
    error_type = ""
    message = ""
    try:
        for item in c:
            visits += 1
            if visits >= MAX_VISITS:
                capped = True
                break
            apply(container, mutation, c, item, visits - 1, visits)
    except Exception as exc:                       # noqa: BLE001 - recorded
        error_type = type(exc).__name__
        message = str(exc)
    row = {
        "container": container, "mutation": mutation,
        "initial_len": initial_len, "visits": visits, "capped": capped,
        "outcome": error_type or "returned",
        "message": message,
        "final_len": len(c),
        "final": describe(c, container),
    }
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
