#!/usr/bin/env python3
"""Experiment E driver: one flagged connection with isolation_level=None, no lock.

    python3 autocommit_driver.py <threads> <cached_statements> [per_thread]
"""
from __future__ import annotations

import collections
import json
import sqlite3
import sys
import threading

from lab import fresh_db


def main() -> None:
    threads = int(sys.argv[1])
    cached = int(sys.argv[2])
    per_thread = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    path = fresh_db(0)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None,
                           cached_statements=cached)
    barrier = threading.Barrier(threads)
    errors: collections.Counter = collections.Counter()
    ok_values: list[list[str]] = [[] for _ in range(threads)]

    def worker(index: int) -> None:
        barrier.wait()
        mine = ok_values[index]
        for sequence in range(per_thread):
            value = f"{index}:{sequence}"
            try:
                conn.execute("INSERT INTO items(name) VALUES (?)", (value,))
                mine.append(value)
            except Exception as exc:                                      # noqa: BLE001
                errors[f"{type(exc).__name__}: {exc}"] += 1

    pool = [threading.Thread(target=worker, args=(index,)) for index in range(threads)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()
    conn.close()

    check = sqlite3.connect(path)
    names = [row[0] for row in check.execute("SELECT name FROM items")]
    check.close()
    counts = collections.Counter(names)
    ok_all = {value for values in ok_values for value in values}
    duplicated = {name: count for name, count in counts.items() if count > 1}
    missing_values = sorted(value for value in ok_all if counts.get(value, 0) == 0)
    missing = len(missing_values)
    result = {
        "threads": threads, "cached_statements": cached, "per_thread": per_thread,
        "expected": threads * per_thread, "ok": sum(len(values) for values in ok_values),
        "errors": dict(sorted(errors.items())), "errors_total": sum(errors.values()),
        "rows": len(names), "distinct": len(counts),
        "dup_extra": sum(count - 1 for count in counts.values() if count > 1),
        "dup_values": len(duplicated), "lost_after_ok": missing,
        "sample_duplicates": [[name, count] for name, count in sorted(duplicated.items())[:3]],
        "sample_missing": missing_values[:3],
    }
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
