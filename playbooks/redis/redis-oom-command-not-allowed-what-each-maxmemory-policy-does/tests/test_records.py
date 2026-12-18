"""The records against each other: the claims the prose makes have to stay true in the JSON."""
from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parents[1]
RESULTS = HERE / "results"


def record(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_every_probe_record_exists():
    repeated = ("01_host", "02_first_oom", "03_policies", "04_volatile", "05_sampling",
                "06_memory", "07_replica", "09_commands")
    for name in repeated + ("08_sources",):
        assert (RESULTS / f"{name}.json").exists(), name
    for name in repeated:
        assert record(name)["runs_each"] == 5, name
    assert record("08_sources")["quotes"], "the quotation record is empty"


def test_the_policy_table_is_the_same_in_every_run():
    policies = record("03_policies")
    for policy, row in policies["summary"].items():
        assert row["accepted_writes"]["min"] == row["accepted_writes"]["max"], policy


def test_noeviction_and_the_volatile_policies_stop_at_the_same_write():
    summary = record("03_policies")["summary"]
    stopping = {row["accepted_writes"]["median"] for name, row in summary.items()
                if row["refused"]}
    assert len(stopping) == 1


def test_the_evicting_policies_accept_every_write():
    for policy in record("03_policies")["evicting_policies"]:
        row = record("03_policies")["summary"][policy]
        assert row["accepted_writes"]["median"] == record("03_policies")["writes_attempted"]


def test_the_volatile_pool_is_exhausted_in_every_policy():
    pool = record("04_volatile")["pool"]["summary"]
    for policy, row in pool.items():
        assert row["ttl_survivors"]["median"] == 0, policy
        assert row["refused"] is True, policy


def test_the_ttl_policy_takes_the_short_side_only():
    order = record("04_volatile")["order"]["summary"]["volatile-ttl"]
    assert order["short_survivors"]["median"] == order["each_class"] - order["burst"]
    assert order["long_survivors"]["median"] == order["each_class"]


def test_the_random_policy_takes_from_both_sides():
    order = record("04_volatile")["order"]["summary"]["volatile-random"]
    assert order["long_survivors"]["median"] < order["each_class"]
    assert order["short_survivors"]["median"] < order["each_class"]


def test_a_larger_sample_keeps_the_middle_band_intact():
    bands = record("05_sampling")["bands"]["summary"]
    assert bands["5"]["survivors"]["mid"]["median"] < bands["50"]["survivors"]["mid"]["median"]
    assert bands["50"]["survivors"]["mid"]["median"] == bands["50"]["group_sizes"]["mid"]


def test_the_oldest_band_loses_exactly_the_evictions_or_more():
    bands = record("05_sampling")["bands"]["summary"]
    evicted = bands["200"]["evicted_keys"]["median"]
    killed = bands["200"]["group_sizes"]["old"] - bands["200"]["survivors"]["old"]["median"]
    assert killed == evicted


def test_lfu_keeps_every_hot_key():
    scan = record("05_sampling")["scan"]["summary"]["allkeys-lfu"]
    assert scan["hot_survivors"]["median"] == scan["hot_keys"]


def test_the_lru_hot_set_is_a_range_not_a_figure():
    scan = record("05_sampling")["scan"]["summary"]["allkeys-lru"]
    assert scan["hot_survivor_pct"]["min"] < scan["hot_survivor_pct"]["max"]


def test_the_overhead_per_key_is_constant_across_sizes():
    cost = record("06_memory")["cost"]["summary"]
    overheads = [row["overhead_per_key"]["median"] for row in cost.values()]
    assert max(overheads) - min(overheads) < 1


def test_the_empty_server_takes_half_of_a_one_mebibyte_ceiling():
    floor = record("06_memory")["floor"]["summary"]
    assert floor["startup_share_pct"]["median"] > 50


def test_the_replica_sits_above_its_own_ceiling():
    replica = record("07_replica")
    assert replica["summary"]["replica_over_ceiling"]["median"] > 0
    assert replica["summary"]["replica_evicted_keys"]["median"] == 0


def test_the_replica_evicts_once_the_flag_is_off():
    replica = record("07_replica")["summary"]
    assert replica["replica_evicted_after_flag_off"]["median"] > 0
    assert replica["replica_keys_after_flag_off"]["median"] < replica["master_keys"]["median"]


def test_the_backlog_costs_keys_against_the_same_ceiling():
    written = record("02_first_oom")["summary"]["written"]["median"]
    with_replica = record("07_replica")["runs"][0]["master_keys_written_before"]
    backlog = record("07_replica")["summary"]["master_replication_backlog"]["median"]
    assert written > with_replica
    assert (written - with_replica) * 1000 < backlog * 1.5


def test_the_command_matrix_agrees_across_runs():
    for row in record("09_commands")["summary"].values():
        assert row["refused_noeviction"] == row["refused_noeviction_any"]


def test_sort_is_refused_without_store():
    assert record("09_commands")["summary"]["SORT read"]["refused_noeviction"] is True


def test_eviction_answers_every_command_in_the_matrix():
    summary = record("09_commands")["summary"]
    assert not any(row["refused_allkeys"] for row in summary.values())


def test_every_quotation_was_found_where_it_was_downloaded():
    sources = record("08_sources")
    assert sources["quote_count"] == sources["found_count"]
    assert sources["missing"] == []


def test_every_quotation_names_its_file():
    for key, row in record("08_sources")["quotes"].items():
        assert row["found"] is True, key
        assert row["file"], key
