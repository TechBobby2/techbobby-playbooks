"""A replica with a smaller ceiling than its master's dataset, and the buffers maxmemory skips.

    python3 probes/07_replica.py      # writes results/07_replica.json
"""
from __future__ import annotations

import json
import pathlib
import statistics
import time

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "07_replica.json"
RUNS = 5
MASTER_PORT = 6410
REPLICA_PORT = 6411
MASTER_MAXMEMORY = "8mb"
REPLICA_MAXMEMORY = "4mb"
EXTRA = 200


def wait_for_link(client: redis.Redis, seconds: float = 20.0) -> dict:
    deadline = time.time() + seconds
    while time.time() < deadline:
        info = client.info("replication")
        if info.get("master_link_status") == "up":
            return info
        time.sleep(0.1)
    return client.info("replication")


def one_run(index: int) -> dict:
    with harness.TcpServer(f"07-master-{index}", MASTER_PORT, "--maxmemory", MASTER_MAXMEMORY,
                           "--maxmemory-policy", "noeviction") as master:
        with harness.TcpServer(f"07-replica-{index}", REPLICA_PORT, "--maxmemory",
                               REPLICA_MAXMEMORY, "--maxmemory-policy", "noeviction",
                               "--replicaof", "127.0.0.1", str(MASTER_PORT)) as replica:
            wait_for_link(replica.client)
            filled = harness.fill(master.client, b"x" * 1024)
            time.sleep(0.5)
            master_memory = harness.memory(master.client)
            replica_memory = harness.memory(replica.client)
            replica_info = replica.client.info("replication")
            replica_stats = harness.stats(replica.client)
            replica_config = replica.client.config_get("replica-ignore-maxmemory")
            full_master = master.client.info("memory")
            backlog_size = master.client.config_get("repl-backlog-size")["repl-backlog-size"]
            replica_clients = master.client.client_list("replica")
            slave_omem = sum(int(client_row.get("omem", 0)) for client_row in replica_clients)
            slave_totmem = sum(int(client_row.get("tot-mem", 0)) for client_row in replica_clients)
            # A write sent to the replica directly, to see which refusal it gives.
            try:
                replica.client.set("direct", "1")
                direct_refused, direct_error = False, None
            except redis.ResponseError as exc:
                direct_refused, direct_error = True, str(exc)
            # Free room on the master, then stop the replica ignoring its ceiling and see whether
            # the writes it applies from the master are evicted or refused.
            freed = master.client.delete(*[f"k{number}" for number in range(1200)])
            time.sleep(0.3)
            replica.client.config_set("replica-ignore-maxmemory", "no")
            replica.client.config_set("maxmemory-policy", "allkeys-lru")
            written = 0
            error = None
            for number in range(EXTRA):
                try:
                    master.client.set(f"extra:{number}", b"x" * 1024)
                    written += 1
                except redis.ResponseError as exc:
                    error = str(exc)
                    break
            time.sleep(0.8)
            after_replica = harness.memory(replica.client)
            return {
                "master_keys": master.client.dbsize(),
                "master_used_memory": master_memory["used_memory"],
                "master_maxmemory": master_memory["maxmemory"],
                "replica_keys": replica.client.dbsize(),
                "replica_used_memory": replica_memory["used_memory"],
                "replica_maxmemory": replica_memory["maxmemory"],
                "replica_over_ceiling": replica_memory["used_memory"] - replica_memory["maxmemory"],
                "replica_evicted_keys": replica_stats["evicted_keys"],
                "replica_ignore_maxmemory": replica_config["replica-ignore-maxmemory"],
                "link_status": replica_info.get("master_link_status"),
                "replica_read_only": replica_info.get("replica_read_only"),
                "master_mem_not_counted_for_evict": master_memory["mem_not_counted_for_evict"],
                "master_replication_backlog": full_master["mem_replication_backlog"],
                "master_mem_clients_slaves": full_master["mem_clients_slaves"],
                "master_mem_aof_buffer": full_master["mem_aof_buffer"],
                "master_mem_clients_normal": full_master["mem_clients_normal"],
                "master_repl_backlog_size_config": backlog_size,
                "replica_client_omem": slave_omem,
                "replica_client_tot_mem": slave_totmem,
                "replica_client_count": len(replica_clients),
                "replica_client_fields": [{key: client_row.get(key) for key in
                                           ("id", "flags", "omem", "tot-mem", "qbuf", "qbuf-free")}
                                          for client_row in replica_clients],
                "master_used_memory_after_free": master.client.info("memory")["used_memory"],
                "keys_deleted_on_master": freed,
                "direct_write_refused": direct_refused,
                "direct_write_error": direct_error,
                "extra_writes_accepted_on_master": written,
                "extra_write_error_on_master": error,
                "replica_keys_after_flag_off": replica.client.dbsize(),
                "replica_used_memory_after_flag_off": after_replica["used_memory"],
                "replica_evicted_after_flag_off": harness.stats(replica.client)["evicted_keys"],
                "replica_keyspace_over_ceiling_after_flag_off":
                    after_replica["used_memory"] - after_replica["maxmemory"],
                "master_keys_written_before": filled["written"],
            }


def spread(rows: list[dict], key: str) -> dict:
    values = [row[key] for row in rows]
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    runs = [one_run(index) for index in range(RUNS)]
    record = {
        "runs_each": RUNS,
        "master_maxmemory": MASTER_MAXMEMORY,
        "replica_maxmemory": REPLICA_MAXMEMORY,
        "extra_writes": EXTRA,
        "runs": runs,
        "summary": {
            "master_keys": spread(runs, "master_keys"),
            "master_used_memory": spread(runs, "master_used_memory"),
            "replica_keys": spread(runs, "replica_keys"),
            "replica_used_memory": spread(runs, "replica_used_memory"),
            "replica_over_ceiling": spread(runs, "replica_over_ceiling"),
            "replica_evicted_keys": spread(runs, "replica_evicted_keys"),
            "replica_ignore_maxmemory": runs[0]["replica_ignore_maxmemory"],
            "link_status": runs[0]["link_status"],
            "master_mem_not_counted_for_evict": spread(runs, "master_mem_not_counted_for_evict"),
            "master_replication_backlog": spread(runs, "master_replication_backlog"),
            "master_repl_backlog_size_config": spread(runs, "master_repl_backlog_size_config"),
            "master_mem_aof_buffer": spread(runs, "master_mem_aof_buffer"),
            "master_mem_clients_slaves": spread(runs, "master_mem_clients_slaves"),
            "replica_client_omem": spread(runs, "replica_client_omem"),
            "replica_client_tot_mem": spread(runs, "replica_client_tot_mem"),
            "direct_write_error": runs[0]["direct_write_error"],
            "extra_writes_accepted_on_master": spread(runs, "extra_writes_accepted_on_master"),
            "replica_keys_after_flag_off": spread(runs, "replica_keys_after_flag_off"),
            "replica_keyspace_over_ceiling_after_flag_off":
                spread(runs, "replica_keyspace_over_ceiling_after_flag_off"),
            "replica_evicted_after_flag_off": spread(runs, "replica_evicted_after_flag_off"),
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["summary"], indent=1))


if __name__ == "__main__":
    main()
