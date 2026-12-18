"""The first refused write under noeviction, five times: where the ceiling sits, what the wire
carries, and what freeing one key buys.

    python3 probes/02_first_oom.py      # writes results/02_first_oom.json
"""
from __future__ import annotations

import json
import pathlib
import statistics

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "02_first_oom.json"
RUNS = 5
MAXMEMORY = "8mb"
VALUE = b"x" * 1024
FREED = 5


def one_run(index: int) -> dict:
    with harness.Server(f"02-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", "noeviction") as server:
        client = server.client
        filled = harness.fill(client, VALUE)
        at_oom = harness.memory(client)
        raw = server.raw_reply("SET wire-probe 1")
        errorstats = harness.errorstats(client)
        setstats = harness.commandstats(client, "set")
        dbsize = client.dbsize()
        # Free one key at a time and see how many writes fit before the next refusal.
        buys = []
        for freed in range(FREED):
            victim = f"k{filled['written'] - 1 - freed}"
            before = client.info("memory")["used_memory"]
            client.delete(victim)
            after_delete = client.info("memory")["used_memory"]
            try:
                client.set(f"probe{freed}", VALUE)
                allowed = True
                error = None
            except redis.ResponseError as exc:
                allowed = False
                error = str(exc)
            after_write = client.info("memory")["used_memory"]
            buys.append({"freed_bytes": before - after_delete, "write_allowed": allowed,
                         "error": error, "used_memory_before": before,
                         "used_memory_after_delete": after_delete,
                         "used_memory_after_write": after_write})
        return {
            "written": filled["written"],
            "error": filled["error"],
            "error_class": filled["error_class"],
            "wire_reply": raw,
            "dbsize_at_first_refusal": dbsize,
            "memory": at_oom,
            "overshoot_bytes": at_oom["used_memory"] - at_oom["maxmemory"],
            "dataset_share_pct": round(100 * at_oom["used_memory_dataset"] / at_oom["maxmemory"], 2),
            "overhead_share_pct": round(100 * at_oom["used_memory_overhead"] / at_oom["maxmemory"], 2),
            "errorstats": errorstats,
            "set_commandstats": setstats,
            "one_key_freed": buys,
            "writes_allowed_after_one_delete":
                sum(1 for row in buys if row["write_allowed"]),
        }


def median(rows: list[dict], key: str, inner: str | None = None):
    values = [row[key] if inner is None else row[key][inner] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    runs = [one_run(index) for index in range(RUNS)]
    record = {
        "runs_each": RUNS,
        "maxmemory": MAXMEMORY,
        "value_bytes": len(VALUE),
        "policy": "noeviction",
        "runs": runs,
        "summary": {
            "written": median(runs, "written"),
            "overshoot_bytes": median(runs, "overshoot_bytes"),
            "dataset_share_pct": median(runs, "dataset_share_pct"),
            "overhead_share_pct": median(runs, "overhead_share_pct"),
            "writes_allowed_after_one_delete": median(runs, "writes_allowed_after_one_delete"),
            "freed_bytes": median([row for run in runs for row in run["one_key_freed"]],
                                  "freed_bytes"),
        },
        "wire_reply_all_runs": sorted({run["wire_reply"] for run in runs}),
        "client_message_all_runs": sorted({run["error"] for run in runs}),
        "client_class_all_runs": sorted({run["error_class"] for run in runs}),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("summary", "wire_reply_all_runs", "client_message_all_runs",
                       "client_class_all_runs")}, ensure_ascii=False, indent=1))
    print("keys:", [run["written"] for run in runs])


if __name__ == "__main__":
    main()
