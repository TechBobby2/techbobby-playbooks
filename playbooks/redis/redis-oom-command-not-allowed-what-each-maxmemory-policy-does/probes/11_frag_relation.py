"""Which two figures mem_fragmentation_ratio is the quotient of, from the recorded replies.

Reads results/06_memory.json instead of a server: every raw INFO memory reply that record kept
is re-read here, and for each one the printed ratio is compared with rss / live used_memory,
rss / allocator_allocated, and the denominator the printed ratio implies. Redis 6.2 computes
it as cron_malloc_stats.process_rss / cron_malloc_stats.zmalloc_used (object.c, total_frag),
two values sampled together by cronUpdateMemoryStats() every 100 ms; INFO prints the allocator
figures from that same sample and never prints zmalloc_used itself.

    python3 probes/11_frag_relation.py      # writes results/11_frag_relation.json
"""
from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "11_frag_relation.json"
MEMORY = HERE.parent / "results" / "06_memory.json"

FORMULA = ("object.c 6.2: mh->total_frag = (float)server.cron_malloc_stats.process_rss / "
           "server.cron_malloc_stats.zmalloc_used")
SAMPLE = ("server.c 6.2: cronUpdateMemoryStats() samples process_rss, zmalloc_used and the "
          "allocator figures together every 100 ms; INFO prints those cached values")


def relation(raw: dict) -> dict:
    rss = raw["used_memory_rss"]
    used = raw["used_memory"]
    allocated = raw["allocator_allocated"]
    printed = raw["mem_fragmentation_ratio"]
    return {
        "used_memory": used,
        "used_memory_rss": rss,
        "allocator_allocated": allocated,
        "printed_ratio": printed,
        "rss_over_used": round(rss / used, 2),
        "rss_over_allocated": round(rss / allocated, 2),
        "implied_denominator": round(rss / printed),
        "printed_equals_rss_over_allocated": rounded(rss / allocated) == printed,
        "printed_equals_rss_over_used": rounded(rss / used) == printed,
    }


def rounded(value: float) -> float:
    return float(f"{value:.2f}")


def main() -> None:
    memory = json.loads(MEMORY.read_text(encoding="utf-8"))
    rows = []
    for index, run in enumerate(memory["rss"]["runs"], start=1):
        rows.append({
            "run": index,
            "at_refusal": relation(run["raw"]["at_refusal"]),
            "after_flush": relation(run["raw"]["after_flush"]),
            "settled": relation(run["raw"]["settled"]),
        })
    checks = [(row[phase]) for row in rows for phase in ("at_refusal", "after_flush", "settled")]
    record = {
        "source_record": "06_memory.json",
        "formula": FORMULA,
        "sampling": SAMPLE,
        "runs": rows,
        "replies_checked": len(checks),
        "printed_equals_rss_over_allocated": sum(
            row["printed_equals_rss_over_allocated"] for row in checks),
        "printed_equals_rss_over_used": sum(
            row["printed_equals_rss_over_used"] for row in checks),
        "phases": {
            "after_flush": {
                "rss": memory["rss"]["summary"]["rss_after_flush"]["median"],
                "allocated": memory["rss"]["summary"]["allocator_allocated_after_flush"]["median"],
                "used": memory["rss"]["summary"]["used_memory_after_flush"]["median"],
                "printed_ratio_median": memory["rss"]["summary"]["fragmentation_after_flush"]["median"],
            },
            "settled": {
                "rss": memory["rss"]["summary"]["rss_settled"]["median"],
                "allocated": memory["rss"]["summary"]["allocator_allocated_settled"]["median"],
                "used": memory["rss"]["summary"]["used_memory_settled"]["median"],
                "printed_ratio_median": memory["rss"]["summary"]["fragmentation_settled"]["median"],
            },
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"replies checked: {len(checks)}; printed == rss/allocated: "
          f"{record['printed_equals_rss_over_allocated']}; printed == rss/used: "
          f"{record['printed_equals_rss_over_used']}")
    for row in rows:
        for phase in ("at_refusal", "after_flush", "settled"):
            item = row[phase]
            print(f"  run {row['run']} {phase:12s} rss {item['used_memory_rss']:,} "
                  f"used {item['used_memory']:,} allocated {item['allocator_allocated']:,} "
                  f"printed {item['printed_ratio']} rss/alloc {item['rss_over_allocated']} "
                  f"rss/used {item['rss_over_used']}")


if __name__ == "__main__":
    main()
