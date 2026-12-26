"""Exercise connbusy.py: classification of the measured messages, explain(), and one_at_a_time().

    python3 probes/07_module.py    # writes results/07_module.json
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SANDBOX))

import asyncpg  # noqa: E402
import connbusy  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "07_module.json"


def load(name: str) -> dict:
    return json.loads((pgprobe.RESULTS / name).read_text(encoding="utf-8"))


def cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "connbusy.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=60)
    return {"args": args, "stdout": done.stdout.strip(), "stderr": done.stderr.strip(),
            "returncode": done.returncode}


async def db_checks(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    measured = {}
    # a real InterfaceError from the guard
    task = asyncio.create_task(conn.fetchval("SELECT pg_sleep(0.2)"))
    await asyncio.sleep(0.03)
    try:
        await conn.fetchval("SELECT 1")
    except Exception as exc:                                          # noqa: BLE001
        measured["another-operation"] = connbusy.explain(exc)
    await task
    # a real 25P02 from a server error inside a transaction
    try:
        async with conn.transaction():
            try:
                await conn.fetchval("SELECT 1/0")
            except Exception:                                         # noqa: BLE001
                pass
            await conn.fetchval("SELECT 1")
    except Exception as exc:                                          # noqa: BLE001
        measured["aborted-transaction"] = connbusy.explain(exc)
    await conn.close()

    # timeout and cancellation explanations
    conn = await asyncpg.connect(cluster.uri())
    try:
        await asyncio.wait_for(conn.fetchval("SELECT pg_sleep(1)"), 0.05)
    except Exception as exc:                                          # noqa: BLE001
        measured["timeout"] = connbusy.explain(exc)
    await conn.close()

    conn = await asyncpg.connect(cluster.uri())
    task = asyncio.create_task(conn.fetchval("SELECT pg_sleep(1)"))
    await asyncio.sleep(0.03)
    task.cancel()
    try:
        await task
    except BaseException as exc:                                      # noqa: BLE001
        measured["cancelled"] = connbusy.explain(exc)
    await conn.close()

    # the same guard text met inside pool.release(): the reset query runs execute(query)
    # without arguments, skips _Atomic and meets Protocol._check_state; the pool then
    # terminates the connection, so the text-only answer "retry" is wrong for this caller.
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    proxy = await pool.acquire()
    task = asyncio.create_task(proxy.fetchval("SELECT pg_sleep(0.3)"))
    await asyncio.sleep(0.03)
    release_explain = {}
    try:
        await pool.release(proxy)
    except Exception as exc:                                          # noqa: BLE001
        release_explain["plain"] = connbusy.explain(exc)
        release_explain["release"] = connbusy.explain(exc, context="release")
    try:
        await task
    except Exception:                                                 # noqa: BLE001
        pass
    await pool.close()
    return measured, release_explain


async def serialised_demo(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async def unlocked(index: int) -> dict:
            started = time.perf_counter()
            try:
                value = await conn.fetchval(
                    "SELECT $1::text FROM (SELECT pg_sleep(0.05)) AS s", f"task-{index}")
                return {"kind": "ok", "value": value, "ms": round((time.perf_counter() - started) * 1000, 1)}
            except Exception as exc:                                  # noqa: BLE001
                return {"kind": type(exc).__name__, "message": str(exc)[:80]}

        plain = await asyncio.gather(*[unlocked(i) for i in range(5)])
        started = time.perf_counter()

        async def locked(index: int) -> dict:
            try:
                async with connbusy.one_at_a_time(conn):
                    value = await conn.fetchval(
                        "SELECT $1::text FROM (SELECT pg_sleep(0.05)) AS s", f"task-{index}")
                return {"kind": "ok", "value": value}
            except Exception as exc:                                  # noqa: BLE001
                return {"kind": type(exc).__name__, "message": str(exc)[:80]}

        guarded = await asyncio.gather(*[locked(i) for i in range(5)])
        guarded_ms = round((time.perf_counter() - started) * 1000, 1)
        return {"gather": 5, "sleep_ms": 50,
                "plain_ok": sum(1 for item in plain if item["kind"] == "ok"),
                "plain_interface": sum(1 for item in plain if item["kind"] == "InterfaceError"),
                "plain_message": next((item["message"] for item in plain
                                       if item["kind"] == "InterfaceError"), None),
                "guarded_ok": sum(1 for item in guarded if item["kind"] == "ok"),
                "guarded_error": sum(1 for item in guarded if item["kind"] != "ok"),
                "guarded_ms": guarded_ms,
                "values": sorted(item.get("value") for item in guarded if item["kind"] == "ok")}
    finally:
        await conn.close()


async def main() -> None:
    collision = load("02_collision.json")
    pool = load("04_pool.json")
    cancel = load("03_cancel.json")
    others = load("05_others.json")
    messages = {
        "another-operation": collision["cells"]["gather2"]["error_message"],
        "released": pool["cells"]["use_after_release"]["second"]["message"],
        "invalid-release": pool["cells"]["wrong_pool_release"]["release"]["message"],
        "closed": pool["cells"]["closed_raw"]["second"]["message"],
        "pool-closed": pool["cells"]["closed_pool"]["second"]["message"],
        "aborted-transaction": cancel["cells"]["timeout_in_tx"]["inside_tx"]["message"],
        "connection-lost": pool["cells"]["release_while_busy"]["task"]["message"],
        "underlying-closed": others["cells"]["underlying_closed"]["second"]["message"],
        "pool-closing": others["cells"]["pool_closing"]["second"]["message"],
        "pool-initializing": others["cells"]["pool_initializing"]["second"]["message"],
        "cursor-state": others["cells"]["cursor_outside_transaction"]["second"]["message"],
    }
    classifications = {}
    for expected, text in messages.items():
        got = connbusy.classify(text)
        classifications[expected] = {"text": text, "kind": got, "matches": got == expected}

    # the class-level rule strings that no measured call produced
    rule_checks = {kind: connbusy.classify(needle) for kind, needle in connbusy.RULES}
    unknown = connbusy.classify("this is not an asyncpg message")

    with pgprobe.Cluster("module") as cluster:
        measured, release_explain = await db_checks(cluster)
        demo = await serialised_demo(cluster)

    payload = {
        "classifications": classifications,
        "rule_checks": rule_checks,
        "unknown_kind": unknown,
        "measured_explains": measured,
        "release_explain": release_explain,
        "demo": demo,
        "constants": {"rules": len(connbusy.RULES), "kinds": len(connbusy.ACTIONS)},
        "cli": {
            "plain": cli([]),
            "text": cli(["--text", "cannot perform operation: another operation is in progress"]),
            "json": cli(["--json", "--text", "connection is closed"]),
            "plain_exit": 0,
        },
        "classify_us": None,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ("classifications", "rule_checks", "demo",
                                             "constants")}, ensure_ascii=False, indent=1)[:2200])
    print("unknown:", unknown, "| cli text:", payload["cli"]["text"]["stdout"])
    print("measured explains:", {k: v["kind"] for k, v in measured.items()})


if __name__ == "__main__":
    asyncio.run(main())
