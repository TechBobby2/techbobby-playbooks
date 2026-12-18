"""guard_write() against a real redis-server 6.2.14, not a stub.

The unit tests above answer with dictionaries; these start the same binary the probes used (the
one inside the redislite wheel), lower its ceiling below what the process already uses, and
check that guard_write reads the eviction counter from stats, the TTL count from keyspace, and
takes the retry branch only where the server is evicting.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

import pytest
import redis

HERE = pathlib.Path(__file__).resolve().parents[1]
BIN = HERE / "vendor" / "pkg" / "redislite" / "bin" / "redis-server"
sys.path.insert(0, str(HERE / "sandbox"))

import oomguard  # noqa: E402 - after sandbox/ is on the path

VALUE = b"x" * 1024

pytestmark = pytest.mark.skipif(not BIN.exists(),
                                reason="redis-server 6.2.14 from the redislite wheel is not unpacked")


class LiveServer:
    """A throwaway redis-server on a unix socket, started with the options a test needs."""

    def __init__(self, directory: pathlib.Path, *config: str):
        directory.mkdir(parents=True, exist_ok=True)
        self.sock = str(directory / "r.sock")
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        argv = [str(BIN), "--port", "0", "--unixsocket", self.sock, "--save", "",
                "--appendonly", "no", "--dir", str(directory),
                "--logfile", str(directory / "r.log"), *config]
        self.proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        for _ in range(200):
            if os.path.exists(self.sock) and self._pingable():
                break
            time.sleep(0.02)
        else:
            raise RuntimeError(f"server did not come up: {(directory / 'r.log').read_text()[-300:]}")
        self.client = redis.Redis(unix_socket_path=self.sock, socket_timeout=20)

    def _pingable(self) -> bool:
        try:
            return bool(redis.Redis(unix_socket_path=self.sock, socket_timeout=2).ping())
        except Exception:                                      # noqa: BLE001 - not up yet
            return False

    def close(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(10)


@pytest.fixture
def server(tmp_path):
    servers: list[LiveServer] = []

    def start(*config: str) -> LiveServer:
        live = LiveServer(tmp_path / f"s{len(servers)}", *config)
        servers.append(live)
        return live

    yield start
    for live in servers:
        live.close()


def test_allkeys_eviction_branch_retries_and_succeeds_when_room_returns(server):
    """A ceiling below the process's own overhead: eviction runs out of keys, the reply is OOM,
    evicted_keys has moved, and one retry after the ceiling is raised writes the key."""
    live = server("--maxmemory-policy", "allkeys-lru")
    client = live.client
    for number in range(40):
        client.set(f"k{number}", VALUE)
    client.config_set("maxmemory", "600000")
    sleeps: list[float] = []

    def sleep_then_raise(seconds: float) -> None:
        sleeps.append(seconds)
        client.config_set("maxmemory", "1mb")

    outcome = oomguard.guard_write(client, "new", VALUE, sleep=sleep_then_raise)
    info = client.info()
    assert outcome["outcome"] == "written" and outcome["attempt"] == 2
    assert len(sleeps) == 1 and 0.05 <= sleeps[0] <= 0.10
    assert info["evicted_keys"] == 40
    assert info["maxmemory_policy"] == "allkeys-lru"


def test_allkeys_eviction_branch_gives_up_after_three_attempts(server):
    live = server("--maxmemory-policy", "allkeys-lru")
    client = live.client
    for number in range(40):
        client.set(f"k{number}", VALUE)
    client.config_set("maxmemory", "600000")
    sleeps: list[float] = []
    outcome = oomguard.guard_write(client, "new", VALUE, sleep=sleeps.append)
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 3
    assert outcome["state"] == "evicting"
    assert len(sleeps) == 2
    assert client.info("stats")["evicted_keys"] == 40


def test_volatile_policy_without_ttl_keys_is_no_candidate_and_not_retried(server):
    live = server("--maxmemory", "600000", "--maxmemory-policy", "volatile-lru")
    sleeps: list[float] = []
    outcome = oomguard.guard_write(live.client, "new", VALUE, sleep=sleeps.append)
    info = live.client.info()
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 1
    assert outcome["state"] == "volatile-no-candidate"
    assert sleeps == []
    assert info.get("db0", {}).get("expires", 0) == 0
    assert info["maxmemory_policy"] == "volatile-lru"


def test_volatile_policy_with_ttl_keys_evicts_and_writes_on_the_first_attempt(server):
    live = server("--maxmemory-policy", "volatile-lru")
    client = live.client
    for number in range(40):
        client.set(f"t{number}", VALUE, ex=600)
    used = client.info("memory")["used_memory"]
    client.config_set("maxmemory", str(used - 8000))
    sleeps: list[float] = []
    outcome = oomguard.guard_write(client, "new", VALUE, sleep=sleeps.append)
    info = client.info()
    assert outcome["outcome"] == "written" and outcome["attempt"] == 1
    assert sleeps == []
    assert info["evicted_keys"] > 0
    assert info["db0"]["expires"] == 40 - info["evicted_keys"]


def test_volatile_policy_drained_of_ttl_keys_is_no_candidate(server):
    """Eviction removes every TTL key on the way to the refusal; with none left, no retry."""
    live = server("--maxmemory-policy", "volatile-lru")
    client = live.client
    for number in range(20):
        client.set(f"t{number}", VALUE, ex=600)
    client.config_set("maxmemory", "600000")
    sleeps: list[float] = []
    outcome = oomguard.guard_write(client, "new", VALUE, sleep=sleeps.append)
    info = client.info()
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 1
    assert outcome["state"] == "volatile-no-candidate"
    assert sleeps == []
    assert info["evicted_keys"] == 20
    assert info.get("db0", {}).get("expires", 0) == 0


def test_a_write_larger_than_the_ceiling_is_not_another_instances_reply(server):
    """A 2 MiB value under a 1 MiB ceiling: bigger than the whole limit, so no policy helps."""
    live = server("--maxmemory", "1mb", "--maxmemory-policy", "noeviction")
    client = live.client
    value = b"y" * (2 * 1024 * 1024)
    written = 0
    while True:
        try:
            client.set(f"k{written}", VALUE)
            written += 1
        except redis.ResponseError:
            break
    outcome = oomguard.guard_write(client, "big", value)
    info = client.info()
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 1
    assert outcome["state"] == "refusing"
    assert "another" not in outcome["message"]
    assert info["used_memory"] > info["maxmemory"]      # the argument buffer is still counted
    assert info["used_memory_peak"] - info["maxmemory"] > len(value)


def test_a_write_larger_than_the_room_left_is_not_another_instances_reply(server):
    """A 2 MiB value under an 8 MiB ceiling with 1 MiB of headroom: the buffer is the headroom.

    Read at once, the reply still counts the value's input buffer; read after the buffer is
    released, the same server shows about 1 MiB of headroom, which a fixed margin would report
    as another instance's reply. The size of the refused value is what tells them apart.
    """
    live = server("--maxmemory", "8mb", "--maxmemory-policy", "noeviction")
    client = live.client
    for number in range(6000):
        client.set(f"k{number}", VALUE)
    value = b"y" * (2 * 1024 * 1024)
    outcome = oomguard.guard_write(client, "big", value)
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 1
    assert outcome["state"] == "refusing"
    for _ in range(40):
        memory = client.info("memory")
        if memory["maxmemory"] - memory["used_memory"] > oomguard.ROOM_MARGIN:
            break
        time.sleep(0.1)
    headroom = memory["maxmemory"] - memory["used_memory"]
    assert headroom > oomguard.ROOM_MARGIN
    assert oomguard.state(dict(memory, maxmemory_policy="noeviction", evicted_keys=0)) == "room"
    assert oomguard.state(dict(memory, maxmemory_policy="noeviction", evicted_keys=0),
                          write_bytes=len(value)) == "refusing"


def test_sixty_thousand_arguments_in_one_sadd_are_not_another_instances_reply(server):
    """The bulk shape: 60,000 arguments cost a quarter of a megabyte more than their wire size."""
    live = server("--maxmemory", "8mb", "--maxmemory-policy", "noeviction")
    client = live.client
    for number in range(6000):
        client.set(f"k{number}", VALUE)
    before = client.info("memory")["used_memory"]
    members = [f"m{number}" for number in range(60000)]
    with pytest.raises(redis.ResponseError):
        client.sadd("big-set", *members)
    memory = client.info()
    cost = memory["used_memory_peak"] - before
    assert memory["maxmemory"] - memory["used_memory"] > oomguard.ROOM_MARGIN
    assert oomguard.state(memory) == "room"
    assert oomguard.state(memory, write_bytes=cost) == "refusing"
