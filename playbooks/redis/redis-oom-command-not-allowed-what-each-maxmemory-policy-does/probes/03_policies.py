"""The same fifteen thousand writes under each of the eight policies.

No key carries a TTL in this probe, which is the point: four of the eight policies need one.

    python3 probes/03_policies.py      # writes results/03_policies.json
"""
from __future__ import annotations

import json
import pathlib
import statistics

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "03_policies.json"
POLICIES = ["noeviction", "allkeys-lru", "allkeys-lfu", "allkeys-random",
            "volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl"]
RUNS = 5
MAXMEMORY = "8mb"
VALUE = b"x" * 1024
WRITES = 15000


def one_run(policy: str, index: int) -> dict:
    with harness.Server(f"03-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        filled = harness.fill(client, VALUE, limit=WRITES)
        memory = harness.memory(client)
        return {
            "policy": policy,
            "accepted_writes": filled["written"],
            "first_error": filled["error"],
            "error_class": filled["error_class"],
            "stored_keys": client.dbsize(),
            "evicted_keys": client.info("stats")["evicted_keys"],
            "used_memory": memory["used_memory"],
            "used_memory_peak": memory["used_memory_peak"],
            "dataset_share_pct": round(100 * memory["used_memory_dataset"] / memory["maxmemory"], 2),
            "errorstats": harness.errorstats(client),
            "set_commandstats": harness.commandstats(client, "set"),
        }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    runs = [one_run(policy, index) for policy in POLICIES for index in range(RUNS)]
    summary = {}
    for policy in POLICIES:
        rows = [row for row in runs if row["policy"] == policy]
        summary[policy] = {
            "accepted_writes": spread(rows, "accepted_writes"),
            "stored_keys": spread(rows, "stored_keys"),
            "evicted_keys": spread(rows, "evicted_keys"),
            "refused": all(row["first_error"] for row in rows),
            "error_class": rows[0]["error_class"],
            "dataset_share_pct": spread(rows, "dataset_share_pct"),
            "used_memory": spread(rows, "used_memory"),
            "used_memory_peak": spread(rows, "used_memory_peak"),
        }
    record = {
        "runs_each": RUNS,
        "maxmemory": MAXMEMORY,
        "value_bytes": len(VALUE),
        "writes_attempted": WRITES,
        "runs": runs,
        "summary": summary,
        "refusing_policies": [policy for policy in POLICIES if summary[policy]["refused"]],
        "evicting_policies": [policy for policy in POLICIES if not summary[policy]["refused"]],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for policy in POLICIES:
        row = summary[policy]
        print(f"{policy:16} writes {row['accepted_writes']['median']:>6} "
              f"stored {row['stored_keys']['median']:>6} evicted {row['evicted_keys']['median']:>6} "
              f"refused {row['refused']} dataset {row['dataset_share_pct']['median']}%")


if __name__ == "__main__":
    main()
