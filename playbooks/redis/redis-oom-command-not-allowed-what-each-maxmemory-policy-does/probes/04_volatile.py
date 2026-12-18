"""What the volatile-* policies do once the TTL keys run out.

A volatile policy can only evict what has a TTL, so the interesting question is what happens when
the no-TTL side of the keyspace grows until the TTL side is gone, and what a write too large for
the reclaimed space does. Four scenarios, five runs each, a fresh server per run.

    python3 probes/04_volatile.py      # writes results/04_volatile.json
"""
from __future__ import annotations

import json
import pathlib
import statistics

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "04_volatile.json"
RUNS = 5
MAXMEMORY = "8mb"
VALUE = b"x" * 1024
TTL = 600
VOLATILE = ("volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl")


def write_until_error(client: redis.Redis, prefix: str, start: int, limit: int,
                      ttl: int | None = None, value: bytes = VALUE) -> dict:
    written = 0
    error = None
    error_class = None
    for index in range(start, start + limit):
        try:
            if ttl is None:
                client.set(f"{prefix}{index}", value)
            else:
                client.set(f"{prefix}{index}", value, ex=ttl)
            written += 1
        except Exception as exc:  # noqa: BLE001 - the refusal is the measurement
            error = str(exc)
            error_class = type(exc).__name__
            break
    return {"written": written, "error": error, "error_class": error_class}


def count(client: redis.Redis, pattern: str) -> int:
    return sum(1 for _ in client.scan_iter(match=pattern, count=1000))


def pool(policy: str, index: int) -> dict:
    """Both sides start level; the no-TTL side then grows until the server refuses."""
    with harness.Server(f"04-pool-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        baseline = 3000
        for number in range(baseline):
            client.set(f"nottl:{number}", VALUE)
            client.set(f"ttl:{number}", VALUE, ex=TTL)
        before = harness.memory(client)
        grew = write_until_error(client, "growth:", 0, 20000)
        after = harness.memory(client)
        return {
            "policy": policy,
            "baseline_each": baseline,
            "used_memory_before": before["used_memory"],
            "nottl_writes_accepted": grew["written"],
            "first_error": grew["error"],
            "error_class": grew["error_class"],
            "nottl_survivors": count(client, "nottl:*") + count(client, "growth:*"),
            "ttl_survivors": count(client, "ttl:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
            "used_memory": after["used_memory"],
            "dataset_share_pct": round(100 * after["used_memory_dataset"] / after["maxmemory"], 2),
            "errorstats": harness.errorstats(client),
        }


def big_value(policy: str, index: int) -> dict:
    """A 2 MiB write when the TTL side is the only thing that can be reclaimed."""
    with harness.Server(f"04-big-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        for number in range(6000):
            client.set(f"nottl:{number}", VALUE)
        for number in range(200):
            client.set(f"ttl:{number}", VALUE, ex=TTL)
        before = harness.memory(client)
        before.update({"mem_clients_normal": client.info("memory")["mem_clients_normal"]})
        payload = b"y" * (2 * 1024 * 1024)
        try:
            client.set("big", payload)
            accepted, error, error_class = True, None, None
        except redis.ResponseError as exc:
            accepted, error, error_class = False, str(exc), type(exc).__name__
        after = harness.memory(client)
        after.update({"mem_clients_normal": client.info("memory")["mem_clients_normal"]})
        return {
            "policy": policy,
            "value_bytes": len(payload),
            "accepted": accepted,
            "error": error,
            "error_class": error_class,
            "used_memory_before": before["used_memory"],
            "used_memory_after": after["used_memory"],
            "dataset_before": before["used_memory_dataset"],
            "dataset_after": after["used_memory_dataset"],
            "clients_before": before["mem_clients_normal"],
            "clients_after": after["mem_clients_normal"],
            "maxmemory": after["maxmemory"],
            "overshoot_bytes": after["used_memory"] - after["maxmemory"],
            "ttl_survivors": count(client, "ttl:*"),
            "nottl_survivors": count(client, "nottl:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
            "stored_big": client.exists("big") == 1,
        }


def order(policy: str, index: int) -> dict:
    """Two TTL lengths, then a small burst: which class the burst displaces."""
    with harness.Server(f"04-order-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        long_ttl, short_ttl = 3600, 60
        ceiling = int(client.config_get("maxmemory")["maxmemory"])
        each = 0
        while client.info("memory")["used_memory"] < ceiling - 2 * len(VALUE):
            client.set(f"long:{each}", VALUE, ex=long_ttl)
            client.set(f"short:{each}", VALUE, ex=short_ttl)
            each += 1
        burst = 400
        for number in range(burst):
            client.set(f"new:{number}", VALUE, ex=long_ttl)
        return {
            "policy": policy,
            "long_ttl_seconds": long_ttl,
            "short_ttl_seconds": short_ttl,
            "each_class": each,
            "burst": burst,
            "used_memory_at_burst": client.info("memory")["used_memory"],
            "long_survivors": count(client, "long:*"),
            "short_survivors": count(client, "short:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
        }


def overshoot(policy: str, index: int) -> dict:
    """One command that allocates more than the room left: the ceiling is checked before it runs."""
    with harness.Server(f"04-overshoot-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        for number in range(6000):
            client.set(f"nottl:{number}", VALUE)
        before = harness.memory(client)
        members = [f"m{number:07d}" for number in range(60000)]
        try:
            client.sadd("bulk", *members)
            accepted, error = True, None
        except redis.ResponseError as exc:
            accepted, error = False, str(exc)
        after = harness.memory(client)
        after["clients_normal"] = client.info("memory")["mem_clients_normal"]
        try:
            client.set("after-bulk", VALUE)
            small_allowed, small_error = True, None
        except redis.ResponseError as exc:
            small_allowed, small_error = False, str(exc)
        recovered = client.delete("bulk")
        try:
            client.set("after-delete", VALUE)
            write_after_delete, delete_error = True, None
        except redis.ResponseError as exc:
            write_after_delete, delete_error = False, str(exc)
        return {
            "policy": policy,
            "baseline_keys": 6000,
            "members_in_one_command": len(members),
            "accepted": accepted,
            "error": error,
            "used_memory_before": before["used_memory"],
            "used_memory_after": after["used_memory"],
            "maxmemory": after["maxmemory"],
            "overshoot_bytes": after["used_memory"] - after["maxmemory"],
            "peak_bytes": after["used_memory_peak"],
            "peak_overshoot_bytes": after["used_memory_peak"] - after["maxmemory"],
            "clients_normal_after": after["clients_normal"],
            "evicted_keys": client.info("stats")["evicted_keys"],
            "bulk_bytes": (client.memory_usage("bulk") or 0) if accepted else 0,
            "small_write_allowed": small_allowed,
            "small_write_error": small_error,
            "keys_deleted": recovered,
            "write_after_delete": write_after_delete,
            "delete_error": delete_error,
        }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    pool_runs = [pool(policy, index) for policy in VOLATILE for index in range(RUNS)]
    big_runs = [big_value(policy, index) for policy in ("volatile-lru", "allkeys-lru")
                for index in range(RUNS)]
    overshoot_runs = [overshoot(policy, index) for policy in ("noeviction", "allkeys-lru")
                      for index in range(RUNS)]
    order_runs = [order(policy, index) for policy in ("volatile-ttl", "volatile-random")
                  for index in range(RUNS)]
    record = {
        "runs_each": RUNS,
        "maxmemory": MAXMEMORY,
        "value_bytes": len(VALUE),
        "ttl_seconds": TTL,
        "pool": {
            "runs": pool_runs,
            "summary": {policy: {
                "baseline_each": pool_runs[0]["baseline_each"],
                "nottl_writes_accepted": spread([row for row in pool_runs
                                                 if row["policy"] == policy],
                                                "nottl_writes_accepted"),
                "nottl_survivors": spread([row for row in pool_runs
                                           if row["policy"] == policy], "nottl_survivors"),
                "ttl_survivors": spread([row for row in pool_runs
                                         if row["policy"] == policy], "ttl_survivors"),
                "evicted_keys": spread([row for row in pool_runs
                                        if row["policy"] == policy], "evicted_keys"),
                "refused": all(row["first_error"] for row in pool_runs
                               if row["policy"] == policy),
                "error_class": [row["error_class"] for row in pool_runs
                                if row["policy"] == policy][0],
            } for policy in VOLATILE},
        },
        "big": {
            "runs": big_runs,
            "summary": {policy: {
                "value_bytes": big_runs[0]["value_bytes"],
                "accepted": all(row["accepted"] for row in big_runs if row["policy"] == policy),
                "overshoot_bytes": spread([row for row in big_runs
                                           if row["policy"] == policy], "overshoot_bytes"),
                "ttl_survivors": spread([row for row in big_runs
                                         if row["policy"] == policy], "ttl_survivors"),
                "nottl_survivors": spread([row for row in big_runs
                                           if row["policy"] == policy], "nottl_survivors"),
                "evicted_keys": spread([row for row in big_runs
                                        if row["policy"] == policy], "evicted_keys"),
                "error_class": [row["error_class"] for row in big_runs
                                if row["policy"] == policy][0],
            } for policy in ("volatile-lru", "allkeys-lru")},
        },
        "overshoot": {
            "runs": overshoot_runs,
            "summary": {policy: {
                "baseline_keys": overshoot_runs[0]["baseline_keys"],
                "members_in_one_command": overshoot_runs[0]["members_in_one_command"],
                "accepted": all(row["accepted"] for row in overshoot_runs
                                if row["policy"] == policy),
                "peak_overshoot_bytes": spread([row for row in overshoot_runs
                                                if row["policy"] == policy],
                                               "peak_overshoot_bytes"),
                "bulk_bytes": spread([row for row in overshoot_runs
                                      if row["policy"] == policy], "bulk_bytes"),
                "evicted_keys": spread([row for row in overshoot_runs
                                        if row["policy"] == policy], "evicted_keys"),
                "small_write_refused": all(not row["small_write_allowed"]
                                           for row in overshoot_runs
                                           if row["policy"] == policy),
                "error_class": [row["error"] for row in overshoot_runs
                                if row["policy"] == policy][0],
            } for policy in ("noeviction", "allkeys-lru")},
        },
        "order": {
            "runs": order_runs,
            "summary": {policy: {
                "long_ttl_seconds": order_runs[0]["long_ttl_seconds"],
                "short_ttl_seconds": order_runs[0]["short_ttl_seconds"],
                "each_class": order_runs[0]["each_class"],
                "burst": order_runs[0]["burst"],
                "long_survivors": spread([row for row in order_runs
                                          if row["policy"] == policy], "long_survivors"),
                "short_survivors": spread([row for row in order_runs
                                           if row["policy"] == policy], "short_survivors"),
                "evicted_keys": spread([row for row in order_runs
                                        if row["policy"] == policy], "evicted_keys"),
            } for policy in ("volatile-ttl", "volatile-random")},
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["pool"]["summary"], indent=1))
    print(json.dumps(record["big"]["summary"], indent=1))
    print(json.dumps(record["overshoot"]["summary"], indent=1))
    print(json.dumps(record["order"]["summary"], indent=1))


if __name__ == "__main__":
    main()
