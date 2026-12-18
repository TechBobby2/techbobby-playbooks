"""Which keys the eviction actually takes: sample size, and LRU against LFU under a scan.

Three measurements: age bands under allkeys-lru at five sample sizes; a narrow TTL gap under
volatile-ttl at the same five sizes, with only twenty short-TTL keys among thousands; and the
LRU against LFU scan.

    python3 probes/05_sampling.py      # writes results/05_sampling.json
"""
from __future__ import annotations

import json
import pathlib
import statistics
import time

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "05_sampling.json"
RUNS = 5
MAXMEMORY = "8mb"
VALUE = b"x" * 1024
# 3 and 10 are the two values redis.conf 6.2 names beside the default of 5; 50 and 200 are the
# ceiling above it. Five runs at each.
BAND_SIZES = (3, 5, 10, 50, 200)
# volatile-ttl ranks by remaining TTL but samples maxmemory-samples keys, so the shortest key is
# only found when the sample meets it. Twenty keys with a 60-second TTL among ~6,700 with 70
# seconds: a ten-second gap, and a minority small enough for a small sample to miss.
TTL_SIZES = (3, 5, 10, 50, 200)
TTL_NEAR_SECONDS = 60
TTL_FAR_SECONDS = 70
TTL_NEAR_KEYS = 20
TTL_BURST = 400


def count(client: redis.Redis, pattern: str) -> int:
    return sum(1 for _ in client.scan_iter(match=pattern, count=1000))


def fill_to(client: redis.Redis, prefix: str, ceiling: int, room: int = 4096) -> int:
    written = 0
    while client.info("memory")["used_memory"] < ceiling - room:
        client.set(f"{prefix}{written}", VALUE)
        written += 1
    return written


def bands(sample_size: int, index: int) -> dict:
    """Three age bands written a second apart, then a burst: how far down the burst eats.

    The LRU clock moves once a second, so a fill that finishes inside one tick leaves every key
    with the same timestamp; the sleeps are what make the bands distinguishable to the server.
    """
    with harness.Server(f"05-bands-{sample_size}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", "allkeys-lru",
                        "--maxmemory-samples", str(sample_size)) as server:
        client = server.client
        ceiling = int(client.config_get("maxmemory")["maxmemory"])
        groups = {"old": [], "mid": [], "new": []}
        filled = 0
        for group in ("old", "mid"):
            while filled < (2000 if group == "old" else 4000):
                client.set(f"{group}:{filled}", VALUE)
                groups[group].append(f"{group}:{filled}")
                filled += 1
            time.sleep(1.1)
        while client.info("memory")["used_memory"] < ceiling - 4096:
            client.set(f"new:{filled}", VALUE)
            groups["new"].append(f"new:{filled}")
            filled += 1
        idle = {group: client.object("idletime", keys[0]) for group, keys in groups.items()}
        burst = 900
        for number in range(burst):
            client.set(f"scan:{number}", VALUE)
        survivors = {group: sum(1 for key in keys if client.exists(key))
                     for group, keys in groups.items()}
        return {
            "sample_size": sample_size,
            "keys_written": filled,
            "group_sizes": {group: len(keys) for group, keys in groups.items()},
            "idle_seconds_first_key": idle,
            "burst": burst,
            "survivors": survivors,
            "survivor_pct": {group: round(100 * survivors[group] / len(keys), 1)
                             for group, keys in groups.items()},
            "scan_survivors": count(client, "scan:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
        }


def scan(policy: str, index: int) -> dict:
    """Hot keys read many times, then a scan of fresh keys: LRU and LFU answer differently."""
    with harness.Server(f"05-scan-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        ceiling = int(client.config_get("maxmemory")["maxmemory"])
        hot_keys = 600
        reads = 20
        for number in range(hot_keys):
            client.set(f"hot:{number}", VALUE)
        for _ in range(reads):
            for number in range(hot_keys):
                client.get(f"hot:{number}")
        cold = fill_to(client, "cold:", ceiling)
        # OBJECT FREQ is answered only when the policy counts frequency; the refusal is a
        # measurement of its own.
        if policy == "allkeys-lfu":
            freq_before = [client.object("freq", f"hot:{number}") for number in range(5)]
            freq_error = None
        else:
            try:
                client.object("freq", "hot:0")
                freq_before, freq_error = [], None
            except redis.ResponseError as exc:
                freq_before, freq_error = [], str(exc)
        burst = 1500
        for number in range(burst):
            client.set(f"scan:{number}", VALUE)
        hot_survivors = count(client, "hot:*")
        return {
            "policy": policy,
            "hot_keys": hot_keys,
            "reads_per_hot_key": reads,
            "cold_keys": cold,
            "burst": burst,
            "hot_survivors": hot_survivors,
            "hot_survivor_pct": round(100 * hot_survivors / hot_keys, 1),
            "cold_survivors": count(client, "cold:*"),
            "scan_survivors": count(client, "scan:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
            "freq_of_five_hot_keys": freq_before,
            "freq_error": freq_error,
        }


def ttl_gap(sample_size: int, index: int) -> dict:
    """volatile-ttl with a narrow TTL gap: which of the twenty short-TTL keys did it find?

    Long-TTL keys are written first until used_memory reaches the 8 MiB ceiling (the ceiling
    is set afterwards), then twenty keys that expire ten seconds earlier, then a burst. Every
    key carries a TTL, so the policy always has candidates; the question is whether a sample
    of maxmemory-samples keys includes one of the twenty shortest.
    """
    with harness.Server(f"05-ttl-{sample_size}-{index}", "--maxmemory", "0",
                        "--maxmemory-policy", "volatile-ttl",
                        "--maxmemory-samples", str(sample_size)) as server:
        client = server.client
        ceiling = 8 * 1024 * 1024
        far = 0
        while client.info("memory")["used_memory"] < ceiling:
            client.set(f"far:{far}", VALUE, ex=TTL_FAR_SECONDS)
            far += 1
        for number in range(TTL_NEAR_KEYS):
            client.set(f"near:{number}", VALUE, ex=TTL_NEAR_SECONDS)
        used_before_ceiling = client.info("memory")["used_memory"]
        client.config_set("maxmemory", "8mb")
        for number in range(TTL_BURST):
            client.set(f"burst:{number}", VALUE, ex=TTL_FAR_SECONDS)
        near_survivors = count(client, "near:*")
        return {
            "sample_size": sample_size,
            "far_keys": far,
            "near_keys": TTL_NEAR_KEYS,
            "near_ttl_seconds": TTL_NEAR_SECONDS,
            "far_ttl_seconds": TTL_FAR_SECONDS,
            "burst": TTL_BURST,
            "used_memory_before_ceiling": used_before_ceiling,
            "near_survivors": near_survivors,
            "near_evicted": TTL_NEAR_KEYS - near_survivors,
            "far_survivors": count(client, "far:*"),
            "burst_survivors": count(client, "burst:*"),
            "evicted_keys": client.info("stats")["evicted_keys"],
        }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    bands_runs = [bands(size, index) for size in BAND_SIZES for index in range(RUNS)]
    ttl_runs = [ttl_gap(size, index) for size in TTL_SIZES for index in range(RUNS)]
    scan_runs = [scan(policy, index) for policy in ("allkeys-lru", "allkeys-lfu")
                 for index in range(RUNS)]
    record = {
        "runs_each": RUNS,
        "maxmemory": MAXMEMORY,
        "value_bytes": len(VALUE),
        "bands": {
            "runs": bands_runs,
            "summary": {str(size): {
                "keys_written": bands_runs[0]["keys_written"],
                "group_sizes": bands_runs[0]["group_sizes"],
                "idle_seconds_first_key": bands_runs[0]["idle_seconds_first_key"],
                "burst": bands_runs[0]["burst"],
                "survivors": {group: spread([{"survivors": row["survivors"][group]}
                                             for row in bands_runs
                                             if row["sample_size"] == size], "survivors")
                              for group in ("old", "mid", "new")},
                "evicted_keys": spread([row for row in bands_runs
                                        if row["sample_size"] == size], "evicted_keys"),
                "mid_killed_each_run": [row["group_sizes"]["mid"] - row["survivors"]["mid"]
                                        for row in bands_runs
                                        if row["sample_size"] == size],
            } for size in BAND_SIZES},
        },
        "ttl": {
            "runs": ttl_runs,
            "summary": {str(size): {
                "far_keys": ttl_runs[0]["far_keys"],
                "near_keys": TTL_NEAR_KEYS,
                "near_ttl_seconds": TTL_NEAR_SECONDS,
                "far_ttl_seconds": TTL_FAR_SECONDS,
                "burst": TTL_BURST,
                "used_memory_before_ceiling": ttl_runs[0]["used_memory_before_ceiling"],
                "near_survivors": spread([row for row in ttl_runs
                                          if row["sample_size"] == size], "near_survivors"),
                "near_evicted": spread([row for row in ttl_runs
                                        if row["sample_size"] == size], "near_evicted"),
                "near_survivors_each_run": [row["near_survivors"] for row in ttl_runs
                                            if row["sample_size"] == size],
                "near_evicted_each_run": [row["near_evicted"] for row in ttl_runs
                                          if row["sample_size"] == size],
                "far_survivors": spread([row for row in ttl_runs
                                         if row["sample_size"] == size], "far_survivors"),
                "burst_survivors": spread([row for row in ttl_runs
                                           if row["sample_size"] == size], "burst_survivors"),
                "evicted_keys": spread([row for row in ttl_runs
                                        if row["sample_size"] == size], "evicted_keys"),
            } for size in TTL_SIZES},
        },
        "scan": {
            "runs": scan_runs,
            "summary": {policy: {
                "hot_keys": scan_runs[0]["hot_keys"],
                "reads_per_hot_key": scan_runs[0]["reads_per_hot_key"],
                "cold_keys": spread([row for row in scan_runs
                                     if row["policy"] == policy], "cold_keys"),
                "hot_survivors": spread([row for row in scan_runs
                                         if row["policy"] == policy], "hot_survivors"),
                "hot_survivor_pct": spread([row for row in scan_runs
                                            if row["policy"] == policy], "hot_survivor_pct"),
                "cold_survivors": spread([row for row in scan_runs
                                          if row["policy"] == policy], "cold_survivors"),
                "evicted_keys": spread([row for row in scan_runs
                                        if row["policy"] == policy], "evicted_keys"),
                "freq_of_five_hot_keys": [row for row in scan_runs
                                          if row["policy"] == policy][0]["freq_of_five_hot_keys"],
                "freq_error": [row for row in scan_runs
                               if row["policy"] == policy][0]["freq_error"],
                "hot_survivors_each_run": [row["hot_survivors"] for row in scan_runs
                                           if row["policy"] == policy],
                "hot_survivor_pct_each_run": [row["hot_survivor_pct"] for row in scan_runs
                                              if row["policy"] == policy],
            } for policy in ("allkeys-lru", "allkeys-lfu")},
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["bands"]["summary"], indent=1))
    print(json.dumps(record["ttl"]["summary"], indent=1))
    print(json.dumps(record["scan"]["summary"], indent=1))


if __name__ == "__main__":
    main()
