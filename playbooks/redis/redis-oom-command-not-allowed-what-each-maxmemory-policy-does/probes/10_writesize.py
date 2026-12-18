"""What an OOM reply leaves behind when the refused command was one large write.

A refusal is raised on the write that would cross the ceiling, and until that decision the
command's arguments sit in the client's input buffer, which used_memory counts. This reads INFO
memory immediately after the refusal, then again after 150 ms and 3 s, and asks the shipped
module for its state twice: once as a caller that passes no write size (the old reading) and
once with the refused command's own size. Three shapes, all under noeviction:

  set_over_ceiling  a 2 MiB value against a 1 MiB ceiling, where the value is larger than the
                    whole limit
  set_with_room     a 2 MiB value against an 8 MiB ceiling with 1,072,016 bytes of headroom,
                    where the value does not fit the room that is left
  sadd              one SADD of 60,000 members against an 8 MiB ceiling, the shape section 7.1
                    of the article measures

    python3 probes/10_writesize.py      # writes results/10_writesize.json
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys
import time

import redis

import redisharness as harness

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

import oomguard  # noqa: E402 - the module the article quotes

OUT = HERE.parent / "results" / "10_writesize.json"
SET_RUNS = 5
SADD_RUNS = 5
ROOM_MARGIN = 64 * 1024

RAW_FIELDS = ("used_memory", "used_memory_rss", "used_memory_peak", "used_memory_overhead",
              "used_memory_startup", "used_memory_dataset", "maxmemory",
              "mem_fragmentation_ratio", "mem_fragmentation_bytes", "allocator_allocated",
              "allocator_active", "allocator_resident", "mem_clients_normal",
              "mem_not_counted_for_evict")

# The three shapes, as (name, ceiling, keys written before the big command).
SHAPES = (("set_over_ceiling", "1mb", 0), ("set_with_room", "8mb", 6000), ("sadd", "8mb", 6000))


def raw_memory(client: redis.Redis) -> dict:
    info = client.info("memory")
    return {key: info[key] for key in RAW_FIELDS}


def client_row(client: redis.Redis) -> dict:
    """The connection's own buffers, as CLIENT LIST reports them."""
    rows = list(client.client_list())
    row = rows[0] if rows else {}
    return {key: row.get(key) for key in ("qbuf", "qbuf-free", "argv-mem", "tot-mem", "omem")}


def read_state(info: dict, write_bytes: int) -> dict:
    """The module's verdict, from the reply a caller that knows the write size hands it."""
    plain = oomguard.state(info)
    aware = oomguard.state(info, write_bytes=write_bytes)
    return {"passing_no_size": plain, "passing_the_size": aware,
            "diagnose_no_size": oomguard.diagnose(info),
            "diagnose_with_size": oomguard.diagnose(info, write_bytes=write_bytes)}


def one_run(shape: str, ceiling: str, keys: int, index: int) -> dict:
    with harness.Server(f"10-{shape}-{index}", "--maxmemory", ceiling,
                        "--maxmemory-policy", "noeviction") as server:
        client = server.client
        if keys:
            for number in range(keys):
                client.set(f"k{number}", b"x" * 1024)
            written = keys
            failure = None
        else:
            filled = harness.fill(client, b"x" * 1024)
            written = filled["written"]
            failure = filled["error"]
        before = raw_memory(client)
        if shape == "sadd":
            payload = [f"m{number}" for number in range(60000)]
            write_bytes = len(b"*2\r\n$4\r\nSADD\r\n$6\r\nbigset\r\n") + sum(
                len(member) + 8 for member in payload)
        else:
            payload = b"y" * (2 * 1024 * 1024)
            write_bytes = len(payload)
        try:
            if shape == "sadd":
                client.sadd("bigset", *payload)
            else:
                client.set("big", payload)
            accepted = True
            error = None
        except redis.ResponseError as exc:
            accepted = False
            error = str(exc)
        immediate = raw_memory(client)
        buffers_at_read = client_row(client)
        evicted = client.info("stats")["evicted_keys"]
        time.sleep(0.15)
        later = raw_memory(client)
        time.sleep(3.0)
        settled = raw_memory(client)
        buffers_settled = client_row(client)
        return {
            "shape": shape,
            "members": len(payload) if shape == "sadd" else None,
            "keys_written": written,
            "fill_error": failure,
            "write_bytes": write_bytes,
            "accepted": accepted,
            "error": error,
            "evicted_keys": evicted,
            "used_memory_before": before["used_memory"],
            "headroom_before": before["maxmemory"] - before["used_memory"],
            "used_memory_immediate": immediate["used_memory"],
            "headroom_immediate": immediate["maxmemory"] - immediate["used_memory"],
            "headroom_after_150ms": later["maxmemory"] - later["used_memory"],
            "headroom_settled": settled["maxmemory"] - settled["used_memory"],
            "used_memory_peak": immediate["used_memory_peak"],
            "peak_over_ceiling": immediate["used_memory_peak"] - immediate["maxmemory"],
            "buffers_at_read": buffers_at_read,
            "buffers_settled": buffers_settled,
            "state_immediate": read_state(immediate, write_bytes),
            "state_after_150ms": read_state(later, write_bytes),
            "state_settled": read_state(settled, write_bytes),
            "raw": {"before": before, "immediate": immediate, "after_150ms": later,
                    "settled": settled},
        }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    runs = [one_run(shape, ceiling, keys, index)
            for shape, ceiling, keys in SHAPES
            for index in range(SADD_RUNS if shape == "sadd" else SET_RUNS)]
    record = {"runs_each": {"set": SET_RUNS, "sadd": SADD_RUNS},
              "room_margin": ROOM_MARGIN,
              "policy": "noeviction"}
    for shape, _ceiling, _keys in SHAPES:
        rows = [row for row in runs if row["shape"] == shape]
        record[shape] = {
            "runs": rows,
            "summary": {key: spread(rows, key) for key in
                        ("keys_written", "write_bytes", "headroom_before", "headroom_immediate",
                         "headroom_after_150ms", "headroom_settled", "used_memory_immediate",
                         "used_memory_peak", "peak_over_ceiling")},
        }
    record["accepted_all_runs"] = sorted({row["accepted"] for row in runs})
    record["error_all_runs"] = sorted({row["error"] for row in runs})
    record["buffers_at_read_all_runs"] = sorted({json.dumps(row["buffers_at_read"], sort_keys=True)
                                                 for row in runs})
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for shape, _ceiling, _keys in SHAPES:
        rows = record[shape]["runs"]
        print(shape, json.dumps(record[shape]["summary"], ensure_ascii=False))
        print("  states:", [row["state_immediate"] for row in rows])
    print("accepted:", record["accepted_all_runs"], "errors:", record["error_all_runs"])


if __name__ == "__main__":
    main()
