"""Which commands the ceiling refuses, and what the same commands do when eviction is allowed.

    python3 probes/09_commands.py      # writes results/09_commands.json
"""
from __future__ import annotations

import json
import pathlib

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "09_commands.json"
RUNS = 5
MAXMEMORY = "8mb"
LOWERED = "7mb"
VALUE = b"x" * 1024
FILL = 7000
BULK = [f"m{number:05d}" for number in range(2000)]
DUMP = None


def prepare(client: redis.Redis) -> str:
    """A key for every command that modifies or deletes something that already exists."""
    client.set("existing", VALUE)
    client.hset("hash", "field", "value")
    client.sadd("set", "member")
    client.zadd("zset", {"member": 1})
    client.rpush("list", "a")
    client.set("ttl-key", VALUE, ex=600)
    client.set("counter-int", 0)
    return "existing"


def run_command(client: redis.Redis, name: str, action) -> dict:
    """No INFO call here: its own reply buffer is memory, and that would move the ceiling."""
    try:
        reply = action()
        return {"command": name, "refused": False, "reply": str(reply)[:80],
                "error": None, "error_class": None}
    except redis.ResponseError as exc:
        return {"command": name, "refused": True, "reply": None, "error": str(exc),
                "error_class": type(exc).__name__}


def transaction_row(client: redis.Redis) -> dict:
    """MULTI, two writes, EXEC: which of the three steps answers with the refusal."""
    client.execute_command("MULTI")
    queue_errors = []
    for name in ("tx:a", "tx:b"):
        try:
            client.execute_command("SET", name, VALUE)
            queue_errors.append(None)
        except redis.ResponseError as exc:
            queue_errors.append(str(exc))
    queue_error = next((error for error in reversed(queue_errors) if error), None)
    try:
        reply = client.execute_command("EXEC")
        exec_error = None
    except redis.ResponseError as exc:
        reply, exec_error = None, str(exc)
    return {"command": "MULTI + SET +EXEC", "refused": bool(queue_error or exec_error),
            "reply": str(reply)[:80], "queue_error": queue_error,
            "queue_errors": queue_errors, "exec_error": exec_error,
            "error": exec_error or queue_error, "error_class": "ResponseError"}


def one_run(policy: str, index: int) -> dict:
    with harness.Server(f"09-{policy}-{index}", "--maxmemory", MAXMEMORY,
                        "--maxmemory-policy", policy) as server:
        client = server.client
        prepare(client)
        sort_info = client.execute_command("COMMAND", "INFO", "SORT")["sort"]
        filled = harness.fill(client, VALUE, limit=FILL)
        # Put the dataset a megabyte and a half over the ceiling, so a refused write is not a
        # question about which reply buffer happened to be allocated a moment earlier.
        client.config_set("maxmemory", LOWERED)
        over_at_start = client.info("memory")["used_memory"] - int(client.config_get(
            "maxmemory")["maxmemory"])
        rows = [
            run_command(client, "SET new key", lambda: client.set("new-key", VALUE)),
            run_command(client, "SET existing XX", lambda: client.set("existing", VALUE, xx=True)),
            run_command(client, "SETNX", lambda: client.setnx("nx-key", VALUE)),
            run_command(client, "APPEND", lambda: client.append("existing", "tail")),
            run_command(client, "SETRANGE", lambda: client.setrange("existing", 0, "abc")),
            run_command(client, "INCR new key", lambda: client.incr("counter")),
            run_command(client, "INCR existing", lambda: client.incr("counter-int")),
            run_command(client, "LPUSH", lambda: client.lpush("list", "b")),
            run_command(client, "HSET", lambda: client.hset("hash", "field2", "v")),
            run_command(client, "SADD", lambda: client.sadd("set", "member2")),
            run_command(client, "ZADD", lambda: client.zadd("zset", {"member2": 2})),
            run_command(client, "XADD", lambda: client.xadd("stream", {"f": "v"})),
            run_command(client, "PFADD", lambda: client.pfadd("hll", "a", "b")),
            run_command(client, "SETEX", lambda: client.setex("setex-key", 600, VALUE)),
            run_command(client, "MSET", lambda: client.mset({"ms:a": VALUE, "ms:b": VALUE})),
            run_command(client, "COPY", lambda: client.copy("existing", "copied")),
            run_command(client, "RENAME", lambda: client.rename("existing", "renamed")),
            run_command(client, "SUNIONSTORE", lambda: client.sunionstore("union", ["set"])),
            run_command(client, "SORT STORE",
                        lambda: client.sort("list", by="nosort", store="sorted")),
            run_command(client, "SORT read", lambda: client.sort("list", by="nosort")),
            run_command(client, "BITFIELD", lambda: client.execute_command(
                "BITFIELD", "bits", "SET", "u8", "0", "255")),
            run_command(client, "EVAL writing", lambda: client.eval(
                "return redis.call('SET', KEYS[1], 'v')", 1, "lua-key")),
            run_command(client, "GET", lambda: client.get("existing")),
            run_command(client, "MGET", lambda: client.mget(["k1", "k2"])),
            run_command(client, "EXISTS", lambda: client.exists("existing")),
            run_command(client, "TTL", lambda: client.ttl("ttl-key")),
            run_command(client, "SCAN", lambda: next(client.scan_iter(count=1))),
            run_command(client, "INFO", lambda: client.info("memory")["used_memory"]),
            run_command(client, "EXPIRE", lambda: client.expire("existing", 600)),
            run_command(client, "PERSIST", lambda: client.persist("ttl-key")),
            run_command(client, "LPOP", lambda: client.lpop("list")),
            run_command(client, "SPOP", lambda: client.spop("set")),
            transaction_row(client),
            run_command(client, "CONFIG SET maxmemory", lambda: client.config_set(
                "maxmemory", MAXMEMORY)),
            run_command(client, "DEL", lambda: client.delete("existing")),
            run_command(client, "UNLINK", lambda: client.unlink("hash")),
        ]
        return {
            "policy": policy,
            "keys_before_commands": filled["written"],
            "fill_error": filled["error"],
            "sort_flags": sorted(sort_info["flags"]),
            "lowered_to": client.config_get("maxmemory")["maxmemory"],
            "bytes_over_ceiling_at_start": over_at_start,
            "used_memory_at_end": client.info("memory")["used_memory"],
            "rows": rows,
            "errorstats": harness.errorstats(client),
            "commandstats": {name: client.info("commandstats").get(f"cmdstat_{name}", {})
                             for name in ("set", "get", "incr", "eval", "exec")},
        }


def main() -> None:
    runs = [one_run(policy, index) for policy in ("noeviction", "allkeys-lru")
            for index in range(RUNS)]
    commands = [row["command"] for row in runs[0]["rows"]]
    summary = {}
    for command in commands:
        cells = {policy: [row for row in next(r["rows"] for r in runs if r["policy"] == policy)
                          if row["command"] == command][0]
                 for policy in ("noeviction", "allkeys-lru")}
        refused_no = [next(row for row in run["rows"] if row["command"] == command)["refused"]
                      for run in runs if run["policy"] == "noeviction"]
        refused_all = [next(row for row in run["rows"] if row["command"] == command)["refused"]
                       for run in runs if run["policy"] == "allkeys-lru"]
        summary[command] = {
            "refused_noeviction": all(refused_no),
            "refused_noeviction_any": any(refused_no),
            "refused_allkeys": any(refused_all),
            "error_noeviction": cells["noeviction"]["error"],
            "error_class": cells["noeviction"]["error_class"],
        }
    def refusal_breakdown(run: dict) -> dict:
        """Where the OOM counter in errorstats came from: fill, direct refusal, queued write."""
        direct = sum(1 for row in run["rows"] if row.get("error_class") == "OutOfMemoryError")
        transaction = next(row for row in run["rows"] if row["command"].startswith("MULTI"))
        queued = sum(1 for error in transaction.get("queue_errors", []) if error)
        return {"fill": 1 if run["fill_error"] else 0, "direct": direct, "queued": queued,
                "errorstats_oom": run["errorstats"].get("OOM", 0),
                "errorstats_execabort": run["errorstats"].get("EXECABORT", 0),
                "errorstats_err": run["errorstats"].get("ERR", 0),
                "script_error_class": next(row["error_class"] for row in run["rows"]
                                          if row["command"] == "EVAL writing")}

    record = {
        "runs_each": RUNS,
        "maxmemory": MAXMEMORY,
        "value_bytes": len(VALUE),
        "fill_keys": FILL,
        "lowered": LOWERED,
        "sort_flags": runs[0]["sort_flags"],
        "refusal_breakdown": [refusal_breakdown(run) for run in runs
                              if run["policy"] == "noeviction"],
        "runs": runs,
        "summary": summary,
        "refused_list": [command for command, row in summary.items()
                         if row["refused_noeviction"]],
        "allowed_list": [command for command, row in summary.items()
                         if not row["refused_noeviction"]],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for command in commands:
        row = summary[command]
        print(f"{command:22} noeviction refused={row['refused_noeviction']!s:5} "
              f"(any={row['refused_noeviction_any']!s:5}) allkeys refused={row['refused_allkeys']!s:5}")


if __name__ == "__main__":
    main()
