"""Decide what to do about an OOM reply, from the reply and from INFO alone.

The reply says the ceiling was reached. It does not say which policy is set, whether the key the
caller is writing carries a TTL, or whether the server was evicting a moment ago. Those three
answers decide whether the write should be retried, rewritten with a TTL, or handed back as an
error, so this module reads them from INFO and returns one of five states.
"""
from __future__ import annotations

import random
import time

POLICIES = ("noeviction", "allkeys-lru", "allkeys-lfu", "allkeys-random",
            "volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl")
VOLATILE_POLICIES = tuple(name for name in POLICIES if name.startswith("volatile-"))
STATES = ("no-ceiling", "room", "evicting", "refusing", "volatile-no-candidate")

OOM_MARK = "OOM command not allowed when used memory > 'maxmemory'"
TRANSACTION_MARK = "Transaction discarded because of previous errors"
SCRIPT_MARK = "Error running script"

# state() is read after an OOM reply. The refusal is raised on the write that would cross the
# ceiling, and the command's own arguments were in the client's input buffer when that check ran,
# so once the reply is sent used_memory is regularly the ceiling itself or a few bytes below it.
# A bulk command is the exception: its buffer can be megabytes, and it is released before INFO
# reads the memory, so the headroom left behind is as wide as the write. Only headroom wider than
# this margin plus the refused write's own size puts the reply outside this server's check.
ROOM_MARGIN = 64 * 1024

# One generator for the process, seeded from the operating system when the module loads: Random()
# with no argument reads os.urandom, so two workers draw different waits. A fresh Random(0) per
# call would hand every client the same jitter, which is the opposite of what the wait is for.
# Tests pass their own generator.
_RNG = random.Random()


def is_oom(reply) -> bool:
    """True for the refusal in every shape it reaches a caller: reply, exception, script error."""
    text = str(reply)
    if OOM_MARK in text:
        return True
    return "command not allowed when used memory > 'maxmemory'" in text


def classify(reply) -> str:
    """Four shapes of the same condition, because they do not reach the caller the same way.

    A discarded transaction is checked first: its reply does not carry the OOM marker, because
    the refusal happened while the command was queued and EXEC only reports that the transaction
    was dropped. Nothing was written, so the caller may send it again.
    """
    text = str(reply)
    if TRANSACTION_MARK in text:
        return "transaction-discarded"
    if not is_oom(text):
        return "not-oom"
    if SCRIPT_MARK in text:
        return "script-refused"
    return "refused"


def headroom(info: dict) -> dict:
    """The three figures that matter, from the memory section of INFO."""
    used = int(info["used_memory"])
    ceiling = int(info["maxmemory"])
    dataset = int(info.get("used_memory_dataset", 0))
    return {
        "used": used,
        "ceiling": ceiling,
        "dataset": dataset,
        "free": ceiling - used if ceiling else 0,
        "under_by": max(0, ceiling - used) if ceiling else 0,
        "used_share": round(100 * used / ceiling, 1) if ceiling else 0.0,
        "dataset_share": round(100 * dataset / ceiling, 1) if ceiling else 0.0,
    }


def keyspace_expires(info: dict) -> int:
    """Keys carrying a TTL, from a flat figure or a raw INFO reply's dbN ``expires`` field."""
    if "expires_keys" in info:
        return int(info["expires_keys"])
    total = 0
    for name, value in info.items():
        if name.startswith("db") and isinstance(value, dict):
            total += int(value.get("expires", 0))
    return total


def state(info: dict, room_margin: int | None = None, write_bytes: int = 0) -> str:
    """One of STATES, from the ceiling, the policy and the expiry and eviction counters.

    Called after an OOM reply, used_memory at or under the ceiling is not "room": the reply is
    raised on the write that would cross the ceiling, and that command's own arguments were
    counted when the check ran. ``write_bytes`` is the size of the command that was refused,
    when the caller knows it: a 2 MiB write refused with 1 MiB of headroom leaves that 1 MiB
    behind once its input buffer is released, and that is not another instance's reply. Headroom
    wider than room_margin (ROOM_MARGIN by default) plus write_bytes is the one reading this
    server's ceiling check cannot produce.
    """
    if room_margin is None:
        room_margin = ROOM_MARGIN
    ceiling = int(info["maxmemory"])
    if ceiling == 0:
        return "no-ceiling"
    used = int(info["used_memory"])
    policy = info.get("maxmemory_policy", "noeviction")
    if ceiling - used > room_margin + max(0, write_bytes):
        return "room"
    if policy in VOLATILE_POLICIES and keyspace_expires(info) == 0:
        return "volatile-no-candidate"
    if policy == "noeviction" or int(info.get("evicted_keys", 0)) == 0:
        return "refusing"
    return "evicting"


def diagnose(info: dict, write_bytes: int = 0) -> str:
    """One sentence for the operator, naming the state and the figure that produced it."""
    figures = headroom(info)
    current = state(info, write_bytes=write_bytes)
    policy = info.get("maxmemory_policy", "noeviction")
    gap = figures["used"] - figures["ceiling"]
    limit = ROOM_MARGIN + max(0, write_bytes)
    if current == "no-ceiling":
        return "no ceiling is set; this server is limited by the host, not by maxmemory"
    if current == "room":
        return (f"{figures['free']:,} bytes of room under {figures['ceiling']:,}, wider than the "
                f"{limit:,} bytes a refusal of this write can leave behind; this reply did not "
                f"come from this server's ceiling check")
    if current == "volatile-no-candidate":
        where = (f"{gap:,} bytes over the ceiling" if gap > 0
                 else f"{figures['under_by']:,} bytes under the ceiling")
        return (f"{policy} can only remove keys with a TTL and the keyspace reports none; "
                f"the server is {where}")
    if current == "evicting":
        where = (f"{gap:,} bytes over the ceiling" if gap > 0
                 else f"{figures['under_by']:,} bytes under the ceiling")
        return (f"{policy} is {where} and has already evicted keys; the policy did not refuse "
                f"before this check, so one retry is worth making")
    refused = (f"{policy} refuses writes at {figures['used_share']}% of the ceiling "
               f"({figures['used']:,} of {figures['ceiling']:,} bytes)")
    if figures["free"] > ROOM_MARGIN:
        written = f"the {write_bytes:,}-byte command" if write_bytes else "the command"
        return (f"{refused}; {written} was counted against the ceiling when the check ran and its "
                f"input buffer was released before this read, so the {figures['free']:,} bytes "
                f"under the ceiling are not room that write could use")
    return refused


def policy_for(ttl_share: float, access: str = "skewed") -> str:
    """Which of the eight policies fits a keyspace where ``ttl_share`` of keys carry a TTL."""
    if not 0.0 <= ttl_share <= 1.0:
        raise ValueError("ttl_share is a fraction between 0 and 1")
    if ttl_share < 1.0:
        # A policy that needs a TTL on every candidate refuses writes the moment the TTL side is
        # gone, which is the failure this function exists to avoid.
        return "allkeys-lfu" if access == "scan" else "allkeys-lru"
    if access == "scan":
        return "allkeys-lfu"
    if access == "uniform":
        return "allkeys-random"
    return "allkeys-lru"


def backoff(attempt: int, base: float = 0.1, cap: float = 2.0, rng=None) -> float:
    """A wait that grows, with jitter, so a fleet of clients does not retry in step.

    The window is ``base * 3 ** (attempt - 1)``, capped, and the wait is 50-100% of it: with the
    defaults, 50-100 ms on the first attempt and 150-300 ms on the second. The generator is
    shared across calls unless one is passed for a test.
    """
    if attempt < 1:
        raise ValueError("attempt counts from 1")
    generator = rng if rng is not None else _RNG
    window = min(cap, base * 3 ** (attempt - 1))
    return round(window * (0.5 + generator.random() / 2), 4)


def should_retry(current: str, attempt: int, deadline: float, now: float) -> bool:
    """A refusal is worth another attempt only while the server is evicting and time remains."""
    if attempt >= 3:
        return False
    if current != "evicting":
        return False
    return now < deadline


def guard_write(client, key: str, value: bytes, ttl: int | None = None, attempts: int = 3,
                clock=None, sleep=None) -> dict:
    """Write once, and on a refusal read the state before deciding what to do about it.

    ``client.info()`` answers memory, stats and keyspace in one reply: used_memory and the
    policy sit in memory, evicted_keys in stats, and the count of keys carrying a TTL is the
    sum of the keyspace section's ``expires`` figures. Reading only the memory section would
    always see zero evictions and no expiry count. The size of the value goes with the reply: a
    refused write larger than the room left behind leaves that room as headroom once its input
    buffer is released, which without the size reads as another instance's reply.
    """
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    deadline = clock() + 2.0
    for attempt in range(1, attempts + 1):
        try:
            if ttl is None:
                client.set(key, value)
            else:
                client.set(key, value, ex=ttl)
            return {"outcome": "written", "attempt": attempt, "state": None, "message": None}
        except Exception as exc:  # noqa: BLE001 - the reply is the input to the decision
            if not is_oom(exc):
                raise
            info = client.info()
            current = state(info, write_bytes=len(value))
            if not should_retry(current, attempt, deadline, clock()):
                return {"outcome": "refused", "attempt": attempt, "state": current,
                        "message": diagnose(info, write_bytes=len(value))}
            sleep(backoff(attempt))
    return {"outcome": "refused", "attempt": attempts, "state": current,
            "message": diagnose(info, write_bytes=len(value))}
