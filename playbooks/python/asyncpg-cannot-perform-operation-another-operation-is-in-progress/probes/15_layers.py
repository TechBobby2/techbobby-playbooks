"""Which layer raises the second call's InterfaceError, read from the exception's own traceback.

    python3 probes/15_layers.py    # writes results/15_layers.json

The same eleven call pairs as 02_collision, plus execute() with and without arguments, plus the
pool release reset. For every InterfaceError the traceback's innermost frame names the raising
function: _Atomic.__enter__ (connection.py) or BaseProtocol._check_state (protocol.pyx).
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402
from common import describe, summarise  # noqa: E402

OUT = pgprobe.RESULTS / "15_layers.json"
RUNS = 5
SLEEP_S = 0.2
SETTLE_S = 0.05

FORM_PAIRS = (
    ("fetchval_then_fetchval", "fetchval", "fetchval"),
    ("execute_then_fetchval", "execute_noargs", "fetchval"),
    ("fetch_then_fetchval", "fetch", "fetchval"),
    ("fetchrow_then_fetchval", "fetchrow", "fetchval"),
    ("executemany_then_fetchval", "executemany", "fetchval"),
    ("fetchval_then_execute", "fetchval", "execute_noargs"),
    ("fetchval_then_fetch", "fetchval", "fetch"),
    ("fetchval_then_fetchrow", "fetchval", "fetchrow"),
    ("fetchval_then_executemany", "fetchval", "executemany"),
    ("cursor_first", "cursor_fetch", "fetchval"),
    ("transaction_begin", "fetchval", "transaction_begin"),
)

EXTRA_PAIRS = (
    ("execute_noargs_then_execute_noargs", "execute_noargs", "execute_noargs"),
    ("execute_noargs_then_execute_args", "execute_noargs", "execute_args"),
    ("execute_args_then_execute_noargs", "execute_args", "execute_noargs"),
    ("execute_args_then_execute_args", "execute_args", "execute_args"),
    ("execute_args_then_fetchval", "execute_args", "fetchval"),
    ("fetchval_then_execute_args", "fetchval", "execute_args"),
)


def us(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1_000_000.0, 2)


def frames_of(exc: BaseException) -> list[dict]:
    frames = []
    tb = exc.__traceback__
    while tb is not None:
        code = tb.tb_frame.f_code
        frames.append({"file": code.co_filename.rsplit("/", 1)[-1],
                       "name": code.co_name.rsplit(".", 1)[-1], "line": tb.tb_lineno})
        tb = tb.tb_next
    return frames


def layer_of(exc: BaseException) -> dict:
    frames = frames_of(exc)
    inner = frames[-1] if frames else {"file": "", "name": "", "line": 0}
    if inner["file"] == "protocol.pyx" and inner["name"] == "_check_state":
        layer, via = "Protocol._check_state", f"protocol.pyx:{inner['line']}"
    elif inner["file"] == "connection.py" and inner["name"] == "__enter__":
        layer, via = "_Atomic.__enter__", f"connection.py:{inner['line']}"
    else:
        layer, via = inner["name"], f"{inner['file']}:{inner['line']}"
    return {"layer": layer, "via": via, "frames": frames[-4:]}


async def first_call(conn: "asyncpg.Connection", kind: str):
    if kind == "fetchval":
        return await conn.fetchval(f"SELECT 'first' FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "fetch":
        return await conn.fetch(f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "fetchrow":
        return await conn.fetchrow(f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "execute_noargs":
        return await conn.execute(f"SELECT pg_sleep({SLEEP_S})")
    if kind == "execute_args":
        return await conn.execute("SELECT pg_sleep($1)", SLEEP_S)
    if kind == "executemany":
        return await conn.executemany("SELECT pg_sleep(0.1)", [(), ()])
    raise ValueError(kind)


async def second_call(conn: "asyncpg.Connection", kind: str):
    if kind == "fetchval":
        return await conn.fetchval("SELECT 1")
    if kind == "fetch":
        return await conn.fetch("SELECT 1")
    if kind == "fetchrow":
        return await conn.fetchrow("SELECT 1")
    if kind == "execute_noargs":
        return await conn.execute("SELECT 1")
    if kind == "execute_args":
        return await conn.execute("SELECT $1::int", 1)
    if kind == "executemany":
        return await conn.executemany("SELECT pg_sleep(0.01)", [()])
    raise ValueError(kind)


async def one_pair(cluster: "pgprobe.Cluster", first: str, second: str) -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        if first == "cursor_fetch":
            async with conn.transaction():
                cursor = await conn.cursor(
                    f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
                task = asyncio.create_task(cursor.fetch(1))
                await asyncio.sleep(SETTLE_S)
                return await _second(conn, second, task)
        if second == "transaction_begin":
            task = asyncio.create_task(first_call(conn, first))
            await asyncio.sleep(SETTLE_S)
            started = time.perf_counter()
            try:
                async with conn.transaction():
                    pass
                record = {"kind": "ok", "us": us(started)}
            except Exception as exc:                                  # noqa: BLE001
                record = {"kind": "error", "us": us(started), **describe(exc),
                          **layer_of(exc)}
            await task
            await conn.fetchval("SELECT 1")
            return record
        task = asyncio.create_task(first_call(conn, first))
        await asyncio.sleep(SETTLE_S)
        return await _second(conn, second, task)
    finally:
        await conn.close()


async def _second(conn: "asyncpg.Connection", second: str, task: "asyncio.Task") -> dict:
    started = time.perf_counter()
    try:
        value = await second_call(conn, second)
        record = {"kind": "ok", "value": str(value)[:40], "us": us(started)}
    except Exception as exc:                                          # noqa: BLE001
        record = {"kind": "error", "us": us(started), **describe(exc), **layer_of(exc)}
    try:
        await task
    except Exception:                                                 # noqa: BLE001
        pass
    return record


def summarise_cell(runs: list[dict]) -> dict:
    errors = [run for run in runs if run["kind"] == "error"]
    layers = sorted({run["layer"] for run in errors})
    vias = sorted({run["via"] for run in errors})
    shapes = {(run["kind"], run.get("layer"), run.get("class"), run.get("message")) for run in runs}
    record = {
        "second_kind": runs[0]["kind"],
        "error_class": errors[0]["class"] if errors else None,
        "error_message": errors[0]["message"] if errors else None,
        "layer": layers[0] if len(layers) == 1 else layers,
        "via": vias[0] if len(vias) == 1 else vias,
        "frames": errors[-1]["frames"] if errors else [],
        "second_us": summarise([run["us"] for run in runs]),
        "runs": len(runs),
        "identical_runs": len(runs) if len(shapes) == 1 else 0,
    }
    return record


async def release_reset(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        proxy = await pool.acquire()
        task = asyncio.create_task(proxy.fetchval("SELECT pg_sleep(0.3)"))
        await asyncio.sleep(SETTLE_S)
        started = time.perf_counter()
        try:
            await pool.release(proxy)
            release = {"kind": "ok", "us": us(started)}
        except Exception as exc:                                      # noqa: BLE001
            release = {"kind": "error", "us": us(started), **describe(exc), **layer_of(exc)}
        try:
            await task
            task_error = {"kind": "ok"}
        except Exception as exc:                                      # noqa: BLE001
            task_error = {"kind": "error", **describe(exc)}
        async with pool.acquire(timeout=5) as fresh:
            after = await fresh.fetchval("SELECT 1")
        return {"release": release, "task": task_error, "after": after}
    finally:
        await pool.close()


def main() -> None:
    with pgprobe.Cluster("layers") as cluster:
        forms = {}
        for key, first, second in FORM_PAIRS:
            runs = [asyncio.run(one_pair(cluster, first, second)) for _ in range(RUNS)]
            forms[key] = summarise_cell(runs)
            print(f"form  {key:32} layer={forms[key]['layer']} via={forms[key]['via']} "
                  f"median={forms[key]['second_us']['median']:.2f} us")
        extras = {}
        for key, first, second in EXTRA_PAIRS:
            runs = [asyncio.run(one_pair(cluster, first, second)) for _ in range(RUNS)]
            extras[key] = summarise_cell(runs)
            print(f"extra {key:32} layer={extras[key]['layer']} via={extras[key]['via']} "
                  f"median={extras[key]['second_us']['median']:.2f} us")
        release_runs = [asyncio.run(release_reset(cluster)) for _ in range(RUNS)]
        first_release = release_runs[0]["release"]
        shapes = {(run["release"]["kind"], run["release"].get("layer"),
                   run["release"].get("class"), run["task"].get("sqlstate"), run["after"])
                  for run in release_runs}
        release = {
            "layer": first_release.get("layer"),
            "via": first_release.get("via"),
            "frames": first_release.get("frames", []),
            "error_class": first_release.get("class"),
            "error_message": first_release.get("message"),
            "task_class": release_runs[0]["task"].get("class"),
            "task_sqlstate": release_runs[0]["task"].get("sqlstate"),
            "after": release_runs[0]["after"],
            "release_us": summarise([run["release"]["us"] for run in release_runs]),
            "runs": len(release_runs),
            "identical_runs": len(release_runs) if len(shapes) == 1 else 0,
        }
        print(f"release reset layer={release['layer']} via={release['via']}")
    atomic = sorted(k for k, v in forms.items() if v["layer"] == "_Atomic.__enter__")
    protocol = sorted(k for k, v in forms.items() if v["layer"] == "Protocol._check_state")
    payload = {
        "meta": {"form_cells": len(forms), "extra_cells": len(extras), "release_cells": 1,
                 "cells": len(forms) + len(extras) + 1, "runs_each": RUNS,
                 "sleep_s": SLEEP_S, "settle_s": SETTLE_S,
                 "atomic_forms": len(atomic), "protocol_forms": len(protocol),
                 "atomic_keys": atomic, "protocol_keys": protocol},
        "forms": forms, "extra": extras, "release": release,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved results/15_layers.json forms={len(forms)} extras={len(extras)} "
          f"atomic={len(atomic)} protocol={len(protocol)}")


if __name__ == "__main__":
    main()
