"""The module against the strings and figures this article recorded."""
from __future__ import annotations

import json
import pathlib
import random
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "sandbox"))

import oomguard  # noqa: E402 - after the sandbox is on the path

RESULTS = HERE / "results"


def record(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


WIRE = "-OOM command not allowed when used memory > 'maxmemory'."
CLIENT = "command not allowed when used memory > 'maxmemory'."
DISCARDED = "Transaction discarded because of previous errors."
SCRIPT = ("Error running script (call to f_219bb33e7c6773035c720850383aa2ebb63d9904): "
          "@user_script:1: @user_script: 1: -OOM command not allowed when used memory > "
          "'maxmemory'.")


def info(used: int, ceiling: int, policy: str = "noeviction", evicted: int = 0,
         expires: int = 0, dataset: int = 0) -> dict:
    return {"used_memory": used, "maxmemory": ceiling, "maxmemory_policy": policy,
            "evicted_keys": evicted, "expires_keys": expires,
            "used_memory_dataset": dataset}


# ------------------------------------------------------------------ is_oom
def test_is_oom_reads_the_wire_reply():
    assert oomguard.is_oom(WIRE) is True


def test_is_oom_reads_the_client_message_with_the_marker_stripped():
    assert oomguard.is_oom(CLIENT) is True


def test_is_oom_reads_a_script_error():
    assert oomguard.is_oom(SCRIPT) is True


def test_is_oom_reads_an_exception_object():
    assert oomguard.is_oom(RuntimeError(WIRE)) is True


def test_is_oom_is_false_for_a_discarded_transaction():
    assert oomguard.is_oom(DISCARDED) is False


def test_is_oom_is_false_for_a_read_only_replica():
    assert oomguard.is_oom("You can't write against a read only replica.") is False


def test_is_oom_is_false_for_an_unrelated_error():
    assert oomguard.is_oom("WRONGTYPE Operation against a key holding the wrong kind of value") \
        is False


def test_is_oom_uses_the_recorded_wire_reply():
    assert oomguard.is_oom(record("02_first_oom")["wire_reply_all_runs"][0]) is True


def test_is_oom_uses_the_recorded_client_message():
    message = record("02_first_oom")["client_message_all_runs"][0]
    assert oomguard.is_oom(message) is True


# ------------------------------------------------------------------ classify
def test_classify_a_plain_refusal():
    assert oomguard.classify(CLIENT) == "refused"


def test_classify_the_wire_reply():
    assert oomguard.classify(WIRE) == "refused"


def test_classify_a_script():
    assert oomguard.classify(SCRIPT) == "script-refused"


def test_classify_a_discarded_transaction():
    assert oomguard.classify(DISCARDED) == "transaction-discarded"


def test_classify_anything_else():
    assert oomguard.classify("ERR unknown command") == "not-oom"


def test_classify_an_exception_object():
    assert oomguard.classify(RuntimeError(DISCARDED)) == "transaction-discarded"


def test_classify_uses_the_recorded_exec_error():
    runs = record("09_commands")["runs"][0]["rows"]
    row = next(row for row in runs if row["command"].startswith("MULTI"))
    assert oomguard.classify(row["exec_error"]) == "transaction-discarded"


def test_classify_uses_the_recorded_eval_error():
    runs = record("09_commands")["runs"][0]["rows"]
    row = next(row for row in runs if row["command"] == "EVAL writing")
    assert oomguard.classify(row["error"]) == "script-refused"


# ------------------------------------------------------------------ headroom
def test_headroom_of_the_recorded_refusal():
    memory = record("02_first_oom")["runs"][0]["memory"]
    figures = oomguard.headroom(memory)
    assert figures["used"] == memory["used_memory"]
    assert figures["ceiling"] == memory["maxmemory"]
    assert figures["free"] == memory["maxmemory"] - memory["used_memory"]


def test_headroom_share_matches_the_recorded_dataset_share():
    memory = record("02_first_oom")["runs"][0]["memory"]
    figures = oomguard.headroom(memory)
    assert figures["dataset_share"] == pytest.approx(
        round(100 * memory["used_memory_dataset"] / memory["maxmemory"], 1))


def test_headroom_with_no_ceiling_reports_zero_share():
    figures = oomguard.headroom(info(1000, 0))
    assert figures["free"] == 0 and figures["used_share"] == 0.0


def test_headroom_negative_free_when_over_the_ceiling():
    figures = oomguard.headroom(info(1200, 1000))
    assert figures["free"] == -200


def test_headroom_used_share_is_a_percentage():
    assert oomguard.headroom(info(500, 1000))["used_share"] == 50.0


# ------------------------------------------------------------------ state
def test_state_no_ceiling():
    assert oomguard.state(info(1000, 0)) == "no-ceiling"


def test_state_room_needs_more_headroom_than_the_margin():
    assert oomguard.state(info(1_000_000, 2_000_000)) == "room"


def test_state_small_headroom_is_not_room():
    assert oomguard.state(info(900, 1000)) == "refusing"


def test_state_exactly_at_the_ceiling_is_not_room():
    assert oomguard.state(info(1000, 1000)) == "refusing"


def test_state_sixteen_bytes_under_the_ceiling_is_not_room():
    # The recorded refusal: used_memory 16 bytes below maxmemory, policy noeviction.
    assert oomguard.state(info(8388608 - 16, 8388608)) == "refusing"


def test_state_takes_a_room_margin_argument():
    assert oomguard.state(info(1000, 2000), room_margin=500) == "room"
    assert oomguard.state(info(1000, 1100), room_margin=500) == "refusing"


def test_state_write_bytes_is_added_to_the_margin():
    # A 1 MiB write refused with exactly 1 MiB of headroom left behind is not another instance.
    assert oomguard.state(info(1_000_000, 2_000_000), write_bytes=1_000_000) == "refusing"
    assert oomguard.state(info(1_000_000, 2_000_000), write_bytes=100) == "room"


def test_state_room_survives_headroom_wider_than_the_write():
    assert oomguard.state(info(500_000, 2_000_000), write_bytes=1_000_000) == "room"


def test_state_of_the_recorded_two_mebibyte_write_after_its_buffer_was_released():
    """The recorded set_with_room run: 150 ms after the refusal the headroom is wide."""
    runs = record("10_writesize")["set_with_room"]["runs"]
    run = next(row for row in runs if row["headroom_after_150ms"] > oomguard.ROOM_MARGIN)
    figures = dict(run["raw"]["after_150ms"])
    figures["maxmemory_policy"] = "noeviction"
    figures["evicted_keys"] = 0
    assert figures["maxmemory"] - figures["used_memory"] > oomguard.ROOM_MARGIN
    assert oomguard.state(figures) == "room"
    assert oomguard.state(figures, write_bytes=run["write_bytes"]) == "refusing"


def test_state_of_the_recorded_sadd_needs_the_arguments_own_bound():
    """60,000 arguments on the wire cost more than the wire: 828,916 bytes, 2,852,512 at the
    check, because every argument is also its own object."""
    run = record("10_writesize")["sadd"]["runs"][0]
    figures = dict(run["raw"]["immediate"])
    figures["maxmemory_policy"] = "noeviction"
    figures["evicted_keys"] = 0
    cost = run["used_memory_peak"] - run["used_memory_before"]
    assert oomguard.state(figures) == "room"
    assert oomguard.state(figures, write_bytes=run["write_bytes"]) == "room"
    assert oomguard.state(figures, write_bytes=cost) == "refusing"


def test_state_refusing_under_noeviction():
    assert oomguard.state(info(1200, 1000)) == "refusing"


def test_state_evicting_under_allkeys_with_a_counter():
    assert oomguard.state(info(1200, 1000, "allkeys-lru", evicted=5)) == "evicting"


def test_state_evicting_at_the_boundary_with_a_counter():
    assert oomguard.state(info(8388608 - 16, 8388608, "allkeys-lru", evicted=5)) == "evicting"


def test_state_refusing_when_the_counter_has_not_moved():
    assert oomguard.state(info(1200, 1000, "allkeys-lru", evicted=0)) == "refusing"


def test_state_volatile_without_a_candidate():
    assert oomguard.state(info(1200, 1000, "volatile-lru")) == "volatile-no-candidate"


def test_state_volatile_with_a_candidate_evicts():
    assert oomguard.state(info(1200, 1000, "volatile-lru", evicted=3, expires=10)) == "evicting"


def test_state_volatile_reads_expires_from_the_keyspace_section():
    flat = {"used_memory": 1200, "maxmemory": 1000, "maxmemory_policy": "volatile-lru",
            "evicted_keys": 3, "db0": {"keys": 10, "expires": 2, "avg_ttl": 0}}
    assert oomguard.keyspace_expires(flat) == 2
    assert oomguard.state(flat) == "evicting"


def test_state_volatile_no_candidate_from_an_empty_keyspace_section():
    flat = {"used_memory": 1200, "maxmemory": 1000, "maxmemory_policy": "volatile-lru",
            "evicted_keys": 0, "db0": {"keys": 10, "expires": 0, "avg_ttl": 0}}
    assert oomguard.state(flat) == "volatile-no-candidate"


def test_state_volatile_sums_expires_across_databases():
    flat = {"used_memory": 1200, "maxmemory": 1000, "maxmemory_policy": "volatile-lru",
            "evicted_keys": 1, "db0": {"keys": 10, "expires": 0},
            "db1": {"keys": 4, "expires": 4}}
    assert oomguard.keyspace_expires(flat) == 4
    assert oomguard.state(flat) == "evicting"


def test_state_of_the_recorded_replica():
    memory = record("07_replica")["runs"][0]
    figures = {"used_memory": memory["replica_used_memory"], "maxmemory": 4194304,
               "maxmemory_policy": "noeviction", "evicted_keys": 0, "expires_keys": 0}
    assert oomguard.state(figures) == "refusing"


@pytest.mark.parametrize("policy", oomguard.POLICIES)
def test_every_policy_produces_a_state(policy: str):
    assert oomguard.state(info(1200, 1000, policy, evicted=1, expires=1)) in oomguard.STATES


# ------------------------------------------------------------------ diagnose
def test_diagnose_no_ceiling_names_the_host():
    assert "host" in oomguard.diagnose(info(1000, 0))


def test_diagnose_room_reports_the_free_bytes():
    message = oomguard.diagnose(info(1_000_000, 2_000_000))
    assert "1,000,000" in message and "ceiling check" in message


def test_diagnose_room_names_the_limit_the_write_allows_for():
    message = oomguard.diagnose(info(1_000_000, 2_000_000), write_bytes=500_000)
    assert f"{(oomguard.ROOM_MARGIN + 500_000):,} bytes" in message


def test_diagnose_refusing_names_the_released_argument_buffer():
    """Wide headroom after a refusal is this server's own write, not another instance."""
    runs = record("10_writesize")["set_with_room"]["runs"]
    run = next(row for row in runs if row["headroom_after_150ms"] > oomguard.ROOM_MARGIN)
    figures = dict(run["raw"]["after_150ms"])
    figures["maxmemory_policy"] = "noeviction"
    figures["evicted_keys"] = 0
    message = oomguard.diagnose(figures, write_bytes=run["write_bytes"])
    assert "2,097,152-byte" in message and "released" in message
    assert "another" not in message


def test_diagnose_volatile_names_the_policy_and_the_gap():
    message = oomguard.diagnose(info(1200, 1000, "volatile-lru"))
    assert "volatile-lru" in message and "200" in message


def test_diagnose_volatile_reports_under_the_ceiling_at_the_boundary():
    message = oomguard.diagnose(info(984, 1000, "volatile-lru"))
    assert "16" in message and "under the ceiling" in message


def test_diagnose_evicting_says_a_retry_is_worth_making():
    assert "retry" in oomguard.diagnose(info(1200, 1000, "allkeys-lru", evicted=4))


def test_diagnose_refusing_reports_the_share():
    assert "120.0%" in oomguard.diagnose(info(1200, 1000))


# ------------------------------------------------------------------ policy_for
def test_policy_for_a_keyspace_with_some_ttl_is_not_volatile():
    assert not oomguard.policy_for(0.5).startswith("volatile")


def test_policy_for_no_ttl_is_not_volatile_either():
    assert oomguard.policy_for(0.0) == "allkeys-lru"


def test_policy_for_a_scan_workload_prefers_frequency():
    assert oomguard.policy_for(0.4, "scan") == "allkeys-lfu"


def test_policy_for_a_uniform_workload_prefers_random():
    assert oomguard.policy_for(1.0, "uniform") == "allkeys-random"


def test_policy_for_rejects_a_share_above_one():
    with pytest.raises(ValueError):
        oomguard.policy_for(1.5)


def test_policy_for_every_choice_is_a_policy_this_server_accepts():
    accepted = record("01_host")["policies_accepted"]
    for share in (0.0, 0.25, 0.5, 1.0):
        for access in ("skewed", "scan", "uniform"):
            assert oomguard.policy_for(share, access) in accepted


# ------------------------------------------------------------------ backoff
def test_backoff_grows_between_attempts():
    low = oomguard.backoff(1, rng=random.Random(0))
    high = oomguard.backoff(2, rng=random.Random(0))
    assert high > low


def test_backoff_is_capped():
    assert oomguard.backoff(9, rng=random.Random(0)) <= 2.0


def test_backoff_stays_inside_its_window():
    for attempt in (1, 2, 3):
        window = min(2.0, 0.1 * 3 ** (attempt - 1))
        value = oomguard.backoff(attempt, rng=random.Random(7))
        assert window * 0.5 <= value <= window


def test_backoff_refuses_attempt_zero():
    with pytest.raises(ValueError):
        oomguard.backoff(0)


def test_backoff_is_not_identical_across_generators():
    first = oomguard.backoff(2, rng=random.Random(1))
    second = oomguard.backoff(2, rng=random.Random(2))
    assert first != second


def test_backoff_first_window_is_fifty_to_hundred_milliseconds():
    for attempt, low, high in ((1, 0.05, 0.10), (2, 0.15, 0.30)):
        value = oomguard.backoff(attempt, rng=random.Random(3))
        assert low <= value <= high


def test_backoff_without_a_generator_varies_between_calls():
    values = {oomguard.backoff(1) for _ in range(6)}
    assert len(values) > 1
    assert all(0.05 <= value <= 0.10 for value in values)


# ------------------------------------------------------------------ should_retry
def test_should_retry_only_while_evicting():
    assert oomguard.should_retry("evicting", 1, deadline=10.0, now=0.0) is True
    assert oomguard.should_retry("refusing", 1, deadline=10.0, now=0.0) is False


def test_should_retry_stops_at_three_attempts():
    assert oomguard.should_retry("evicting", 3, deadline=10.0, now=0.0) is False


def test_should_retry_stops_at_the_deadline():
    assert oomguard.should_retry("evicting", 1, deadline=1.0, now=1.0) is False


# ------------------------------------------------------------------ guard_write
class FakeClient:
    """A client that refuses a fixed number of writes and answers INFO from a dict."""

    def __init__(self, refusals: int, figures: dict):
        self.refusals = refusals
        self.figures = figures
        self.writes = 0
        self.info_calls = 0
        self.info_sections = []

    def set(self, key, value, ex=None):
        self.writes += 1
        if self.writes <= self.refusals:
            raise RuntimeError(CLIENT)
        return True

    def info(self, section=None):
        self.info_calls += 1
        self.info_sections.append(section)
        return self.figures


def test_guard_write_writes_on_the_first_attempt():
    client = FakeClient(0, info(500, 1000))
    outcome = oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert outcome["outcome"] == "written" and outcome["attempt"] == 1
    assert client.info_calls == 0


def test_guard_write_retries_while_evicting():
    client = FakeClient(1, info(1200, 1000, "allkeys-lru", evicted=9))
    outcome = oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert outcome["outcome"] == "written" and outcome["attempt"] == 2
    assert client.info_calls == 1


def test_guard_write_gives_up_under_noeviction():
    client = FakeClient(5, info(1200, 1000, "noeviction"))
    outcome = oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert outcome["outcome"] == "refused" and outcome["state"] == "refusing"


def test_guard_write_gives_up_when_the_volatile_pool_is_empty():
    client = FakeClient(5, info(1200, 1000, "volatile-lru"))
    outcome = oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert outcome["state"] == "volatile-no-candidate"
    assert "TTL" in outcome["message"]


def test_guard_write_reraises_an_unrelated_error():
    class Broken(FakeClient):
        def set(self, key, value, ex=None):
            raise RuntimeError("WRONGTYPE")

    with pytest.raises(RuntimeError):
        oomguard.guard_write(Broken(0, info(1, 2)), "k", b"v", sleep=lambda seconds: None)


def test_guard_write_stops_at_the_deadline():
    clock = iter([0.0, 0.0, 3.0, 3.0, 3.0])
    client = FakeClient(5, info(1200, 1000, "allkeys-lru", evicted=9))
    outcome = oomguard.guard_write(client, "k", b"v", clock=lambda: next(clock),
                                   sleep=lambda seconds: None)
    assert outcome["outcome"] == "refused"


def test_guard_write_passes_the_ttl_through():
    seen = {}

    class Recorder(FakeClient):
        def set(self, key, value, ex=None):
            seen["ex"] = ex
            return True

    oomguard.guard_write(Recorder(0, info(1, 2)), "k", b"v", ttl=600)
    assert seen["ex"] == 600


def test_guard_write_reads_every_section_in_one_info_call():
    client = FakeClient(5, info(1200, 1000, "noeviction"))
    oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert client.info_calls == 1
    assert client.info_sections == [None]


def test_guard_write_reads_evictions_and_expires_from_a_raw_info_reply():
    figures = {"used_memory": 1200, "maxmemory": 1000, "maxmemory_policy": "volatile-lru",
               "evicted_keys": 3, "db0": {"keys": 5, "expires": 2, "avg_ttl": 0}}
    client = FakeClient(1, figures)
    outcome = oomguard.guard_write(client, "k", b"v", sleep=lambda seconds: None)
    assert outcome["outcome"] == "written" and outcome["attempt"] == 2


def test_guard_write_refuses_a_volatile_server_with_no_ttl_keys():
    figures = {"used_memory": 1200, "maxmemory": 1000, "maxmemory_policy": "volatile-lru",
               "evicted_keys": 0, "db0": {"keys": 5, "expires": 0, "avg_ttl": 0}}
    sleeps = []
    client = FakeClient(5, figures)
    outcome = oomguard.guard_write(client, "k", b"v", sleep=sleeps.append)
    assert outcome["outcome"] == "refused" and outcome["attempt"] == 1
    assert outcome["state"] == "volatile-no-candidate"
    assert sleeps == []


# ------------------------------------------------------------------ the records behind the shapes
def test_the_five_refusing_policies_are_the_five_the_module_expects():
    refusing = record("03_policies")["refusing_policies"]
    assert set(refusing) == set(oomguard.POLICIES) - {"allkeys-lru", "allkeys-lfu",
                                                      "allkeys-random"}


def test_the_module_accepts_exactly_the_policies_the_server_accepted():
    assert sorted(oomguard.POLICIES) == sorted(record("01_host")["policies_accepted"])


def test_the_states_are_distinct():
    assert len(set(oomguard.STATES)) == len(oomguard.STATES)
