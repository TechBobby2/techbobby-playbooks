"""The host, the build and the configuration the rest of the numbers belong to.

    python3 probes/01_host.py      # writes results/01_host.json
"""
from __future__ import annotations

import json
import os
import pathlib
import platform

import redis

import redisharness as harness

OUT = pathlib.Path(__file__).resolve().parents[1] / "results" / "01_host.json"
ACCEPTED = ["noeviction", "allkeys-lru", "allkeys-lfu", "allkeys-random",
            "volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl"]
# The names the current eviction page lists. Two of them do not exist in the measured server.
DOC_NAMES = ACCEPTED + ["allkeys-lrm", "volatile-lrm"]


def os_release() -> str:
    """The image identifies itself in /etc/issue here; /etc/os-release is not present."""
    for candidate in ("/etc/issue", "/etc/os-release"):
        path = pathlib.Path(candidate)
        if path.exists():
            first = path.read_text().splitlines()[0].strip()
            if first and not first.startswith("PRETTY_NAME"):
                return first
            for line in path.read_text().splitlines():
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    return platform.platform()


def main() -> None:
    with harness.Server("01") as server:
        client = server.client
        server_info = client.info("server")
        # CONFIG SET is the only way to see which policy names this build knows: the message
        # names the whole accepted set when the argument is wrong.
        policy_acceptance = {}
        for name in DOC_NAMES:
            try:
                client.config_set("maxmemory-policy", name)
                policy_acceptance[name] = {"accepted": True, "message": "OK"}
            except redis.ResponseError as exc:
                policy_acceptance[name] = {"accepted": False, "message": str(exc)}
        client.config_set("maxmemory-policy", "noeviction")
        rejected = [name for name, row in policy_acceptance.items() if not row["accepted"]]
        accepted_here = [name for name, row in policy_acceptance.items() if row["accepted"]]
        record = {
            "runs_each": 5,
            "config_runs": 1,
            "host": {
                "kernel": platform.release(),
                "machine": platform.machine(),
                "os_release": os_release(),
                "python": platform.python_version(),
                "redis_py": redis.__version__,
                "cpus": os.cpu_count(),
            },
            "server": {
                "redis_version": server_info["redis_version"],
                "redis_git_sha1": server_info["redis_git_sha1"],
                "mode": server_info["redis_mode"],
                "arch_bits": server_info["arch_bits"],
                "os": server_info["os"],
                "process_id": server_info["process_id"],
                "executable": str(harness.BIN.relative_to(harness.ROOT)),
                "binary_bytes": harness.BIN.stat().st_size,
            },
            "config": {
                "maxmemory_at_start": client.config_get("maxmemory")["maxmemory"],
                "maxmemory_policy_at_start": client.config_get("maxmemory-policy")["maxmemory-policy"],
                "maxmemory_samples": client.config_get("maxmemory-samples")["maxmemory-samples"],
                "replica_ignore_maxmemory":
                    client.config_get("replica-ignore-maxmemory")["replica-ignore-maxmemory"],
                "maxmemory_clients": client.config_get("maxmemory-clients"),
                "appendonly": client.config_get("appendonly")["appendonly"],
                "save": client.config_get("save")["save"],
            },
            "policy_acceptance": policy_acceptance,
            "policies_accepted": accepted_here,
            "policies_in_docs": DOC_NAMES,
            "policies_rejected": rejected,
            "policy_rejection_message": policy_acceptance[rejected[0]]["message"],
            "memory_at_start": harness.memory(client),
            "errorstats_at_start": harness.errorstats(client),
        }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("host", "server", "config", "policies_rejected")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
