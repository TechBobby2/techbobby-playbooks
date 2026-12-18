"""What a key costs, what a small ceiling leaves for data, and what the process keeps after a
flush.

The flush scenario reads the raw INFO memory fields three times: at the refusal, right after
FLUSHALL, and again after one cronUpdateMemoryStats period (100 ms), because used_memory_rss
and mem_fragmentation_ratio are a cached pair refreshed by serverCron, not a live computation.

    python3 probes/06_memory.py      # writes results/06_memory.json
"""
from __future__ import annotations

import json
import pathlib
import statistics
import time

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "06_memory.json"
RUNS = 5


def per_key(value_bytes: int, steps: list[int], index: int) -> dict:
    with harness.Server(f"06-cost-{value_bytes}-{index}") as server:
        client = server.client
        value = b"x" * value_bytes
        base = client.info("memory")["used_memory"]
        marks = [{"keys": 0, "used_memory": base}]
        written = 0
        for target in steps:
            while written < target:
                client.set(f"k{written}", value)
                written += 1
            marks.append({"keys": target, "used_memory": client.info("memory")["used_memory"]})
        points = marks[1:]
        slopes = [(points[number]["used_memory"] - points[number - 1]["used_memory"])
                  / (points[number]["keys"] - points[number - 1]["keys"])
                  for number in range(1, len(points))]
        per_key_bytes = statistics.median(slopes)
        return {
            "value_bytes": value_bytes,
            "steps": steps,
            "marks": points,
            "bytes_per_key": per_key_bytes,
            "overhead_per_key": per_key_bytes - value_bytes,
        }


def floor(index: int) -> dict:
    """A one-megabyte ceiling: how much of it is the server before any key is written."""
    with harness.Server(f"06-floor-{index}", "--maxmemory", "1mb",
                        "--maxmemory-policy", "noeviction") as server:
        client = server.client
        start = harness.memory(client)
        filled = harness.fill(client, b"x" * 1024)
        at_oom = harness.memory(client)
        at_full = client.info("memory")
        return {
            "maxmemory": at_oom["maxmemory"],
            "startup_bytes": start["used_memory_startup"],
            "used_memory_before_keys": start["used_memory"],
            "keys_written": filled["written"],
            "used_memory_at_refusal": at_oom["used_memory"],
            "dataset_at_refusal": at_oom["used_memory_dataset"],
            "overhead_at_refusal": at_oom["used_memory_overhead"],
            "dataset_share_pct": round(100 * at_oom["used_memory_dataset"] / at_oom["maxmemory"], 2),
            "startup_share_pct": round(100 * start["used_memory_startup"] / at_oom["maxmemory"], 2),
            "overhead_share_pct": round(100 * at_oom["used_memory_overhead"] / at_oom["maxmemory"], 2),
            "baseline_bytes": start["used_memory"] - start["used_memory_startup"],
            "key_table_overhead_bytes": at_oom["used_memory_overhead"]
            - start["used_memory_startup"],
            "dataset_perc_reported": at_full["used_memory_dataset_perc"],
            "allocator_allocated": at_full["allocator_allocated"],
            "allocator_active": at_full["allocator_active"],
            "allocator_resident": at_full["allocator_resident"],
            "mem_fragmentation_ratio": at_full["mem_fragmentation_ratio"],
        }


def shrink(policy: str, index: int) -> dict:
    """Lower the ceiling under a live dataset, then raise it again."""
    with harness.Server(f"06-shrink-{policy}-{index}", "--maxmemory-policy", policy) as server:
        client = server.client
        for number in range(6000):
            client.set(f"k{number}", b"x" * 1024)
        before = harness.memory(client)
        client.config_set("maxmemory", "4mb")
        lowered = harness.memory(client)
        try:
            client.set("after-lower", b"x" * 1024)
            refused, error = False, None
        except redis.ResponseError as exc:
            refused, error = True, str(exc)
        after_write = harness.memory(client)
        client.config_set("maxmemory", "0")
        try:
            client.set("after-raise", b"x" * 1024)
            allowed, raise_error = True, None
        except redis.ResponseError as exc:
            allowed, raise_error = False, str(exc)
        return {
            "policy": policy,
            "keys": 6000,
            "used_memory_before_lowering": before["used_memory"],
            "maxmemory_after_lowering": lowered["maxmemory"],
            "used_memory_over_new_ceiling": lowered["used_memory"] - lowered["maxmemory"],
            "write_refused": refused,
            "error": error,
            "used_memory_after_write": after_write["used_memory"],
            "evicted_keys": client.info("stats")["evicted_keys"],
            "write_allowed_after_raise": allowed,
            "raise_error": raise_error,
        }


RAW_FIELDS = ("used_memory", "used_memory_rss", "used_memory_peak", "used_memory_overhead",
              "used_memory_startup", "used_memory_dataset", "maxmemory",
              "mem_fragmentation_ratio", "mem_fragmentation_bytes", "allocator_allocated",
              "allocator_active", "allocator_resident", "allocator_frag_ratio",
              "allocator_frag_bytes", "allocator_rss_ratio", "rss_overhead_ratio",
              "rss_overhead_bytes", "mem_not_counted_for_evict")


def raw_memory(client: redis.Redis) -> dict:
    info = client.info("memory")
    return {key: info[key] for key in RAW_FIELDS}


def rss(index: int) -> dict:
    """Fill to the ceiling, flush, and read the process again, before and after the cron sample.

    used_memory_rss and mem_fragmentation_ratio are not computed from the live reply: serverCron
    samples process_rss and zmalloc_used together every 100 ms (cronUpdateMemoryStats), and
    INFO prints that pair. The three reads are taken at the refusal, immediately after
    FLUSHALL (same cached pair as the refusal), and 150 ms later (a fresh pair).
    """
    with harness.Server(f"06-rss-{index}", "--maxmemory", "8mb",
                        "--maxmemory-policy", "noeviction") as server:
        client = server.client
        start = harness.memory(client)
        filled = harness.fill(client, b"x" * 1024)
        at_oom = harness.memory(client)
        raw_at_oom = raw_memory(client)
        client.flushall()
        after = harness.memory(client)
        raw_after = raw_memory(client)
        time.sleep(0.15)
        settled = harness.memory(client)
        raw_settled = raw_memory(client)
        return {
            "keys_written": filled["written"],
            "used_memory_start": start["used_memory"],
            "rss_start": start["used_memory_rss"],
            "used_memory_at_refusal": at_oom["used_memory"],
            "rss_at_refusal": at_oom["used_memory_rss"],
            "fragmentation_at_refusal": at_oom["mem_fragmentation_ratio"],
            "used_memory_after_flush": after["used_memory"],
            "rss_after_flush": after["used_memory_rss"],
            "fragmentation_after_flush": after["mem_fragmentation_ratio"],
            "fragmentation_bytes_after_flush": raw_after["mem_fragmentation_bytes"],
            "allocator_allocated_after_flush": raw_after["allocator_allocated"],
            "ratio_rss_over_live_used_after_flush":
                round(raw_after["used_memory_rss"] / raw_after["used_memory"], 2),
            "used_memory_settled": settled["used_memory"],
            "rss_settled": settled["used_memory_rss"],
            "fragmentation_settled": settled["mem_fragmentation_ratio"],
            "fragmentation_bytes_settled": raw_settled["mem_fragmentation_bytes"],
            "allocator_allocated_settled": raw_settled["allocator_allocated"],
            "ratio_rss_over_live_used_settled":
                round(raw_settled["used_memory_rss"] / raw_settled["used_memory"], 2),
            "dbsize_after_flush": client.dbsize(),
            "raw": {"at_refusal": raw_at_oom, "after_flush": raw_after, "settled": raw_settled},
        }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    cost_runs = ([per_key(64, [2000, 4000, 8000, 16000], index) for index in range(RUNS)]
                 + [per_key(1024, [2000, 4000, 8000, 16000], index) for index in range(RUNS)]
                 + [per_key(10240, [500, 1000, 2000, 4000], index) for index in range(RUNS)])
    floor_runs = [floor(index) for index in range(RUNS)]
    shrink_runs = [shrink(policy, index) for policy in ("noeviction", "allkeys-lru")
                   for index in range(RUNS)]
    rss_runs = [rss(index) for index in range(RUNS)]
    record = {
        "runs_each": RUNS,
        "cost": {
            "runs": cost_runs,
            "summary": {str(size): {
                "bytes_per_key": spread([row for row in cost_runs
                                         if row["value_bytes"] == size], "bytes_per_key"),
                "overhead_per_key": spread([row for row in cost_runs
                                            if row["value_bytes"] == size], "overhead_per_key"),
            } for size in (64, 1024, 10240)},
        },
        "floor": {
            "runs": floor_runs,
            "summary": {
                "maxmemory": floor_runs[0]["maxmemory"],
                "startup_bytes": floor_runs[0]["startup_bytes"],
                "keys_written": spread(floor_runs, "keys_written"),
                "dataset_at_refusal": spread(floor_runs, "dataset_at_refusal"),
                "dataset_share_pct": spread(floor_runs, "dataset_share_pct"),
                "startup_share_pct": spread(floor_runs, "startup_share_pct"),
            },
        },
        "shrink": {
            "runs": shrink_runs,
            "summary": {policy: {
                "keys": 6000,
                "maxmemory_after_lowering": shrink_runs[0]["maxmemory_after_lowering"],
                "used_memory_over_new_ceiling": spread([row for row in shrink_runs
                                                        if row["policy"] == policy],
                                                       "used_memory_over_new_ceiling"),
                "write_refused": [row["write_refused"] for row in shrink_runs
                                  if row["policy"] == policy][0],
                "error": [row["error"] for row in shrink_runs if row["policy"] == policy][0],
                "evicted_keys": spread([row for row in shrink_runs
                                        if row["policy"] == policy], "evicted_keys"),
                "write_allowed_after_raise": all(row["write_allowed_after_raise"]
                                                 for row in shrink_runs
                                                 if row["policy"] == policy),
            } for policy in ("noeviction", "allkeys-lru")},
        },
        "rss": {
            "runs": rss_runs,
            "summary": {
                "keys_written": spread(rss_runs, "keys_written"),
                "used_memory_at_refusal": spread(rss_runs, "used_memory_at_refusal"),
                "rss_at_refusal": spread(rss_runs, "rss_at_refusal"),
                "fragmentation_at_refusal": spread(rss_runs, "fragmentation_at_refusal"),
                "used_memory_after_flush": spread(rss_runs, "used_memory_after_flush"),
                "rss_after_flush": spread(rss_runs, "rss_after_flush"),
                "fragmentation_after_flush": spread(rss_runs, "fragmentation_after_flush"),
                "fragmentation_bytes_after_flush":
                    spread(rss_runs, "fragmentation_bytes_after_flush"),
                "allocator_allocated_after_flush":
                    spread(rss_runs, "allocator_allocated_after_flush"),
                "ratio_rss_over_live_used_after_flush":
                    spread(rss_runs, "ratio_rss_over_live_used_after_flush"),
                "used_memory_settled": spread(rss_runs, "used_memory_settled"),
                "rss_settled": spread(rss_runs, "rss_settled"),
                "fragmentation_settled": spread(rss_runs, "fragmentation_settled"),
                "fragmentation_bytes_settled": spread(rss_runs, "fragmentation_bytes_settled"),
                "allocator_allocated_settled": spread(rss_runs, "allocator_allocated_settled"),
                "ratio_rss_over_live_used_settled":
                    spread(rss_runs, "ratio_rss_over_live_used_settled"),
            },
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["cost"]["summary"], indent=1))
    print(json.dumps(record["floor"]["summary"], indent=1))
    print(json.dumps(record["shrink"]["summary"], indent=1))
    print(json.dumps(record["rss"]["summary"], indent=1))


if __name__ == "__main__":
    main()
