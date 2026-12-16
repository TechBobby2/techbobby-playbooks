"""The wall: how many connections fit, which message each role meets, and how long refusal takes.

Two clusters are built with different reservation settings. On each, five cycles fill the slots
from one role at a time, record the exact FATAL text and SQLSTATE of the refusing attempt, and
then count how many connections each of the other two roles can still open.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "02_wall.json"
RUNS = 5
MAX_CONNECTIONS = 24
SUPERUSER_RESERVED = 3


def describe(exc: BaseException) -> dict:
    return {
        "class": type(exc).__name__,
        "sqlstate": getattr(exc, "sqlstate", None),
        "message": str(exc).strip().splitlines()[0] if str(exc).strip() else "",
    }


async def try_connect(cluster: pgprobe.Cluster, user: str, database: str = "appdb") -> dict:
    started = time.perf_counter()
    try:
        conn = await asyncpg.connect(cluster.uri(user=user, database=database), timeout=10)
    except Exception as exc:  # noqa: BLE001 - the refusal is the measurement
        return {"ok": False, "ms": (time.perf_counter() - started) * 1000.0,
                **describe(exc)}
    return {"ok": True, "ms": (time.perf_counter() - started) * 1000.0, "conn": conn}


async def pg_stat_snapshot(conn: asyncpg.Connection) -> dict:
    rows = await conn.fetch(
        "SELECT state, count(*)::int AS n FROM pg_stat_activity "
        "WHERE backend_type = 'client backend' GROUP BY state ORDER BY state")
    return {row["state"] or "null": row["n"] for row in rows}


async def fill_until_refused(cluster: pgprobe.Cluster, user: str, cap: int = 40) -> dict:
    held = []
    refusal = None
    for _ in range(cap):
        result = await try_connect(cluster, user)
        if result["ok"]:
            held.append(result["conn"])
        else:
            refusal = result
            break
    return {"held": held, "accepted": len(held), "refusal": refusal}


async def cycle(cluster: pgprobe.Cluster, reserved: int) -> dict:
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
    record: dict = {"reserved_connections": reserved}

    first = await fill_until_refused(cluster, "app")
    held = first["held"]
    record["app_accepted"] = first["accepted"]
    record["app_refusal"] = {key: first["refusal"][key]
                             for key in ("class", "sqlstate", "message", "ms")}

    again = await try_connect(cluster, "app")
    record["app_second_refusal"] = {key: again[key] for key in ("class", "sqlstate", "message")}

    res_fill = await fill_until_refused(cluster, "res")
    held += res_fill["held"]
    record["res_accepted"] = res_fill["accepted"]
    record["res_refusal"] = {key: res_fill["refusal"][key]
                             for key in ("class", "sqlstate", "message", "ms")}

    super_fill = await fill_until_refused(cluster, "postgres")
    held += super_fill["held"]
    record["super_accepted"] = super_fill["accepted"]
    record["super_refusal"] = {key: super_fill["refusal"][key]
                               for key in ("class", "sqlstate", "message", "ms")}

    # At the hard wall even a superuser is refused; an application role meets the same text.
    at_wall = await try_connect(cluster, "app")
    record["app_at_hard_wall"] = {key: at_wall[key] for key in ("class", "sqlstate", "message")}
    record["app_at_hard_wall_ms"] = at_wall["ms"]
    res_wall = await try_connect(cluster, "res")
    record["res_at_hard_wall_message"] = res_wall["message"]

    snapshot = await pg_stat_snapshot(held[-1])
    record["client_backends_at_wall"] = sum(snapshot.values())
    record["states_at_wall"] = snapshot

    for conn in held:
        await conn.close()
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
    return record


async def run_case(name: str, reserved: int) -> dict:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": reserved}
    with pgprobe.Cluster(f"wall_{name}", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE ROLE res LOGIN IN ROLE pg_use_reserved_connections")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        runs = []
        for _ in range(RUNS):
            runs.append(await cycle(cluster, reserved))
        config = {
            "max_connections": int(cluster.psql("SHOW max_connections")),
            "superuser_reserved_connections": int(
                cluster.psql("SHOW superuser_reserved_connections")),
            "reserved_connections": int(cluster.psql("SHOW reserved_connections")),
            "server_version": cluster.psql("SHOW server_version"),
        }
        return {"config": config, "runs": runs}


def aggregate(runs: list[dict]) -> dict:
    """Every count is identical across runs or it is reported as a list; timings get a range."""
    out: dict = {}
    keys = runs[0].keys()
    for key in keys:
        values = [run[key] for run in runs]
        if isinstance(values[0], (int, float)) and not isinstance(values[0], bool):
            if all(isinstance(v, (int, float)) for v in values):
                out[key] = {"median": pgprobe.median(values), "min": min(values),
                            "max": max(values), "same": len(set(values)) == 1}
                continue
        if isinstance(values[0], dict):
            sub: dict = {}
            for inner in values[0].keys():
                items = [run[key][inner] for run in runs]
                if all(isinstance(item, (int, float)) and not isinstance(item, bool)
                       for item in items):
                    sub[inner] = {"median": pgprobe.median(items), "min": min(items),
                                  "max": max(items), "same": len(set(items)) == 1}
                else:
                    sub[inner] = items[0] if len(set(items)) == 1 else items
            out[key] = sub
            continue
        out[key] = values[0] if len(set(map(str, values))) == 1 else values
    return out


async def main() -> None:
    cases = {}
    for name, reserved in (("plain", 0), ("reserved2", 2)):
        raw = await run_case(name, reserved)
        cases[name] = {"config": raw["config"], "runs_each": RUNS,
                       "summary": aggregate(raw["runs"]), "runs": raw["runs"]}
        print(name, json.dumps(cases[name]["summary"], indent=1))
    payload = {"max_connections": MAX_CONNECTIONS,
               "superuser_reserved_connections": SUPERUSER_RESERVED,
               "runs_each": RUNS, "cases": cases}
    pgprobe.write_result("02_wall.json", payload)


if __name__ == "__main__":
    asyncio.run(main())
