"""Why a for loop over a mutating dict can end after a few keys without an error.

Reads the dict and iterator fields of CPython 3.12 from memory (ctypes) when a loop returns.
"""
from __future__ import annotations

import collections
import ctypes
import json
import sys
import threading
import time

KEYS = 2000
DURATION = 0.4

# CPython 3.12 PyDictObject: PyObject_HEAD (16), ma_used (8) at 16, ma_version_tag at 24,
# ma_keys at 32. PyDictKeysObject: dk_refcnt 0, dk_log2_size 8, ..., dk_usable 16,
# dk_nentries 24. dictiterobject: di_dict 16, di_used 24, di_pos 32, di_result 40, len 48.
MA_USED = 16
MA_KEYS = 32
DK_USABLE = 16
DK_NENTRIES = 24
DI_USED = 24
DI_POS = 32
DI_LEN = 48


def dict_state(d: dict) -> tuple[int, int, int]:
    base = id(d)
    ma_used = ctypes.c_ssize_t.from_address(base + MA_USED).value
    keys = ctypes.c_void_p.from_address(base + MA_KEYS).value
    usable = ctypes.c_ssize_t.from_address(keys + DK_USABLE).value
    nentries = ctypes.c_ssize_t.from_address(keys + DK_NENTRIES).value
    return ma_used, usable, nentries


def iter_state(it) -> tuple[int, int, int]:
    base = id(it)
    di_used = ctypes.c_ssize_t.from_address(base + DI_USED).value
    di_pos = ctypes.c_ssize_t.from_address(base + DI_POS).value
    length = ctypes.c_ssize_t.from_address(base + DI_LEN).value
    return di_used, di_pos, length


def build() -> dict:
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


def main() -> None:
    interval = float(sys.argv[1])
    sys.setswitchinterval(interval)
    d = build()
    stop = threading.Event()
    writer = threading.Thread(target=writer_loop, args=(stop, d), daemon=True)
    writer.start()
    returns = 0
    failures = 0
    messages: dict[str, int] = {}
    counts: collections.Counter[int] = collections.Counter()
    kinds = collections.Counter()
    small: list[dict] = []
    cursor_min = None
    cursor_max = None
    nentries_min = None
    nentries_max = None
    began = time.monotonic()
    while time.monotonic() - began < DURATION:
        it = iter(d)
        count = 0
        try:
            while True:
                next(it)
                count += 1
        except StopIteration:
            returns += 1
            di_used, di_pos, length = iter_state(it)
            ma_used, usable, nentries = dict_state(d)
            counts[min(count, 11)] += 1
            cursor_min = di_pos if cursor_min is None else min(cursor_min, di_pos)
            cursor_max = di_pos if cursor_max is None else max(cursor_max, di_pos)
            nentries_min = nentries if nentries_min is None else min(nentries_min, nentries)
            nentries_max = nentries if nentries_max is None else max(nentries_max, nentries)
            if di_pos > nentries:
                kinds["past_the_end"] += 1
            elif di_pos == nentries:
                kinds["at_the_end"] += 1
            else:
                kinds["other"] += 1
            if count <= 10 and len(small) < 12:
                small.append({"count": count, "di_pos": di_pos, "nentries": nentries,
                              "ma_used": ma_used, "usable": usable, "len_field": length,
                              "di_used": di_used})
        except RuntimeError as exc:
            failures += 1
            messages[f"RuntimeError: {exc}"] = messages.get(f"RuntimeError: {exc}", 0) + 1
        finally:
            del it
    elapsed = time.monotonic() - began
    stop.set()
    writer.join(timeout=5)
    small_kinds = collections.Counter(
        "past_the_end" if row["di_pos"] > row["nentries"]
        else ("at_the_end" if row["di_pos"] == row["nentries"] else "other") for row in small)
    print(json.dumps({
        "interval": interval, "elapsed_s": round(elapsed, 3), "returns": returns,
        "failures": failures, "messages": messages,
        "min_count": min((size for size in counts if size != 11), default=None),
        "zero_count": counts.get(0, 0), "small_returns_le_10": sum(
            value for size, value in counts.items() if size <= 10),
        "count_hist": {str(size): value for size, value in sorted(counts.items())},
        "kinds": dict(kinds), "small_kinds": dict(small_kinds),
        "cursor_min": cursor_min, "cursor_max": cursor_max,
        "nentries_min": nentries_min, "nentries_max": nentries_max,
        "examples": small[:8], "final_len": len(d),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
