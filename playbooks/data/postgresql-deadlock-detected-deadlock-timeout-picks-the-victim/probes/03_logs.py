"""What the server log holds after a deadlock, with log_lock_waits off and on.

Part A: a cluster with the defaults (log_lock_waits off, log_min_messages warning), five
deadlocks; every line the victim's backend wrote is recorded without the timestamp prefix.

Part B: a cluster with log_lock_waits on: five deadlocks (the LOG line "detected deadlock
while waiting ... after N ms" and the DETAIL naming the process holding the lock), then five
waits with no cycle that end in a COMMIT after 1.3 s (the "still waiting" LOG line and the
"acquired" LOG line, each with its own millisecond figure).
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "03_logs.json"
RUNS = 5
PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \S+ \[\d+\] ")
LOG_TS = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} ")
DETECTED = re.compile(r"LOG:  process (\d+) detected deadlock while waiting for (\w+) on "
                      r"transaction (\d+) after ([\d.]+) ms")
STILL = re.compile(r"LOG:  process (\d+) still waiting for (\w+) on transaction (\d+) after "
                   r"([\d.]+) ms")
ACQUIRED = re.compile(r"LOG:  process (\d+) acquired (\w+) on transaction (\d+) after "
                      r"([\d.]+) ms")


def body(line: str) -> str:
    return PREFIX.sub("", line)


def mark(cluster) -> int:
    return len(cluster.log.read_text(errors="replace").splitlines())


def since(cluster, start: int) -> list[str]:
    return cluster.log.read_text(errors="replace").splitlines()[start:]


def parse_fields(lines: list[str]) -> dict:
    """The ERROR block: message, DETAIL (with its continuation lines), HINT, CONTEXT, STATEMENT."""
    messages: list[str] = []
    detail: list[str] = []
    last = None
    for line in lines:
        text = body(line)
        if "ERROR:" in text:
            messages.append(text.split("ERROR:", 1)[1].strip())
            last = "error"
        elif text.startswith("DETAIL:") or line.startswith("\t"):
            detail.append(text.split("DETAIL:", 1)[1].strip() if text.startswith("DETAIL:")
                          else text.strip())
            last = "detail"
        elif text.startswith("HINT:"):
            messages_hint = text.split("HINT:", 1)[1].strip()
            messages.append("HINT: " + messages_hint)
            last = None
        elif text.startswith("CONTEXT:") or text.startswith("STATEMENT:"):
            last = None
        else:
            if last == "detail" and line.startswith("\t"):
                detail.append(text.strip())
    return {"errors": [m for m in messages if not m.startswith("HINT:")],
            "detail": detail,
            "hint": [m[6:] for m in messages if m.startswith("HINT: ")]}


def error_blocks(lines: list[str]) -> list[dict]:
    """Split a log slice into ERROR blocks: each starts at an ERROR line."""
    blocks: list[list[str]] = []
    current: list[str] = []
    in_block = False
    for line in lines:
        text = body(line)
        if "ERROR:" in text:
            if current:
                blocks.append(current)
            current = [line]
            in_block = True
        elif in_block and (text.startswith("DETAIL:") or text.startswith("HINT:")
                           or text.startswith("CONTEXT:") or text.startswith("STATEMENT:")
                           or line.startswith("\t")):
            current.append(line)
        else:
            if current:
                blocks.append(current)
            current = []
            in_block = False
    if current:
        blocks.append(current)
    return [parse_fields(block) for block in blocks]


async def deadlock_once(cluster) -> dict:
    admin = await asyncpg.connect(cluster.uri())
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await admin.execute("TRUNCATE accounts")
        await admin.execute("INSERT INTO accounts VALUES (1,100),(2,100),(3,100)")
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        await asyncio.sleep(0.1)
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        outcomes = {}
        for name, task in (("a", task_a), ("b", task_b)):
            try:
                await task
                outcomes[name] = {"ok": True, "at_ms": round((time.perf_counter() - t0) * 1000, 1)}
            except Exception as exc:  # noqa: BLE001
                outcomes[name] = {"ok": False, "sqlstate": getattr(exc, "sqlstate", None),
                                  "at_ms": round((time.perf_counter() - t0) * 1000, 1)}
        await a.execute("ROLLBACK")
        await b.execute("ROLLBACK")
        return outcomes
    finally:
        await a.close()
        await b.close()
        await admin.close()


async def wait_once(cluster, hold_s: float = 1.3) -> dict:
    admin = await asyncpg.connect(cluster.uri())
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await admin.execute("TRUNCATE accounts")
        await admin.execute("INSERT INTO accounts VALUES (1,100),(2,100),(3,100)")
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 1")
        await b.execute("BEGIN")
        t0 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 1"))
        await asyncio.sleep(hold_s)
        await a.execute("COMMIT")
        await task_b
        waited = round((time.perf_counter() - t0) * 1000, 1)
        await b.execute("ROLLBACK")
        return {"waited_ms": waited}
    finally:
        await a.close()
        await b.close()
        await admin.close()


async def scenario(cluster, name: str):
    admin = await asyncpg.connect(cluster.uri())
    await admin.execute("CREATE TABLE accounts (id int PRIMARY KEY, balance int NOT NULL)")
    await admin.close()
    if name == "default":
        runs = []
        for index in range(1, RUNS + 1):
            start = mark(cluster)
            outcomes = await deadlock_once(cluster)
            lines = since(cluster, start)
            blocks = error_blocks(lines)
            still = [body(line) for line in lines if "still waiting" in line or "detected deadlock" in line]
            runs.append({"run": index, "outcomes": outcomes, "error_blocks": blocks,
                         "still_waiting_or_detected_lines": len(still),
                         "raw_error_block": [body(line) for line in lines
                                             if "ERROR:" in line or "DETAIL:" in line
                                             or line.startswith("\t") or "HINT:" in line
                                             or "CONTEXT:" in line or "STATEMENT:" in line]})
        return {"log_lock_waits": "off", "log_min_messages": "warning", "runs": runs}
    waits = []
    for index in range(1, RUNS + 1):
        start = mark(cluster)
        outcome = await wait_once(cluster)
        lines = since(cluster, start)
        still = [body(line) for line in lines if STILL.search(line)]
        acquired = [body(line) for line in lines if ACQUIRED.search(line)]
        details = [body(line) for line in lines if body(line).startswith("DETAIL:")]
        waits.append({
            "run": index, "waited_ms": outcome["waited_ms"],
            "still_waiting": still[0] if still else None,
            "still_after_ms": float(STILL.search(still[0]).group(4)) if still else None,
            "acquired": acquired[-1] if acquired else None,
            "acquired_after_ms": float(ACQUIRED.search(acquired[-1]).group(4)) if acquired else None,
            "details": details,
        })
    deadlocks = []
    for index in range(1, RUNS + 1):
        start = mark(cluster)
        outcomes = await deadlock_once(cluster)
        lines = since(cluster, start)
        detected = [body(line) for line in lines if DETECTED.search(line)]
        blocks = error_blocks(lines)
        deadlocks.append({
            "run": index, "outcomes": outcomes,
            "detected": detected[0] if detected else None,
            "detected_after_ms": float(DETECTED.search(detected[0]).group(4)) if detected else None,
            "details": [body(line) for line in lines if body(line).startswith("DETAIL:")],
            "error_block": blocks,
        })
    return {"log_lock_waits": "on", "log_min_messages": "warning", "waits": waits,
            "deadlocks": deadlocks}


def median_of(values: list[float]) -> dict:
    clean = [v for v in values if v is not None]
    return pgprobe.summarise(clean) if clean else {}


async def main_async() -> dict:
    report: dict = {"runs_each": RUNS, "log_line_prefix": "%m [%p]  "}
    with pgprobe.Cluster("logs_default") as cluster:
        report["default"] = await scenario(cluster, "default")
        report["default"]["log_line_prefix"] = await _show(cluster, "log_line_prefix")
        report["default"]["log_min_messages_setting"] = await _show(cluster, "log_min_messages")
    with pgprobe.Cluster("logs_lock_waits", {"log_lock_waits": "on"}) as cluster:
        report["lock_waits_on"] = await scenario(cluster, "lock_waits_on")
        report["lock_waits_on"]["log_lock_waits_setting"] = await _show(cluster, "log_lock_waits")
    default = report["default"]["runs"]
    blocks = [block for run in default for block in run["error_blocks"]]
    report["summary"] = {
        "default_runs": RUNS,
        "default_still_or_detected": sorted({run["still_waiting_or_detected_lines"]
                                              for run in default}),
        "default_messages": sorted({m for b in blocks for m in b["errors"]}),
        "default_hints": sorted({h for b in blocks for h in b["hint"]}),
        "default_detail_line_counts": sorted({len(b["detail"]) for b in blocks}),
        "contexts": sorted({body(line).split("CONTEXT:", 1)[1].strip()
                            for run in default for line in run["raw_error_block"]
                            if "CONTEXT:" in line}),
        "statements": sorted({body(line).split("STATEMENT:", 1)[1].strip()
                              for run in default for line in run["raw_error_block"]
                              if "STATEMENT:" in line}),
        "lock_waits_on_still_after_ms": median_of(
            [w["still_after_ms"] for w in report["lock_waits_on"]["waits"]]),
        "lock_waits_on_acquired_after_ms": median_of(
            [w["acquired_after_ms"] for w in report["lock_waits_on"]["waits"]]),
        "lock_waits_on_waited_ms": median_of(
            [w["waited_ms"] for w in report["lock_waits_on"]["waits"]]),
        "lock_waits_on_detected_after_ms": median_of(
            [d["detected_after_ms"] for d in report["lock_waits_on"]["deadlocks"]]),
        "lock_waits_on_still_lines": sorted({w["still_waiting"] is not None
                                              for w in report["lock_waits_on"]["waits"]}),
        "lock_waits_on_detected_lines": sorted({d["detected"] is not None
                                                 for d in report["lock_waits_on"]["deadlocks"]}),
    }
    return report


async def _show(cluster, name: str) -> str:
    conn = await asyncpg.connect(cluster.uri())
    try:
        return await conn.fetchval(f"SHOW {name}")
    finally:
        await conn.close()


def main() -> None:
    report = asyncio.run(main_async())
    pgprobe.write_result("03_logs.json", report)
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
