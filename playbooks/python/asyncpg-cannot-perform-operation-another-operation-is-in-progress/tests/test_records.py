"""The JSON every probe wrote: counts, messages and the relations the article quotes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
COLLISION = json.loads((RESULTS / "02_collision.json").read_text(encoding="utf-8"))
CANCEL = json.loads((RESULTS / "03_cancel.json").read_text(encoding="utf-8"))
POOL = json.loads((RESULTS / "04_pool.json").read_text(encoding="utf-8"))
OTHERS = json.loads((RESULTS / "05_others.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
TIMING = json.loads((RESULTS / "12_timing.json").read_text(encoding="utf-8"))
PRE = json.loads((RESULTS / "13_preexisting.json").read_text(encoding="utf-8"))
SPREAD = json.loads((RESULTS / "14_spread.json").read_text(encoding="utf-8"))
LAYERS = json.loads((RESULTS / "15_layers.json").read_text(encoding="utf-8"))
PROXY_LOCK = json.loads((RESULTS / "16_proxy_lock.json").read_text(encoding="utf-8"))
CANCEL_WAIT = json.loads((RESULTS / "17_cancel_wait.json").read_text(encoding="utf-8"))
PROXY_CONTEXT = json.loads((RESULTS / "18_proxy_context.json").read_text(encoding="utf-8"))

GUARD = "cannot perform operation: another operation is in progress"


def test_host_record():
    assert HOST["driver"]["asyncpg"] == "0.32.0"
    assert HOST["server_version"] == "16.2"
    assert HOST["python"] == "3.12.16"
    assert HOST["pool_default_min_size"] == HOST["pool_default_max_size"] == 10
    assert HOST["pool_runtime"] == {"min_size": 10, "max_size": 10}
    assert HOST["interface_error_is_postgres_error"] is False
    assert HOST["interface_error_has_sqlstate"] is False
    assert HOST["connect_timeout_default"] == 60
    assert HOST["pool_default_max_queries"] == 50000


def test_collision_meta_and_gathers():
    meta = COLLISION["meta"]
    assert meta["cells"] == 16 and meta["runs_each"] == 5
    assert meta["gather_sizes"] == [2, 3, 5, 10, 20]
    assert meta["roundtrip_us"]["n"] == 30 and meta["roundtrip_us"]["median"] > 0
    for size in meta["gather_sizes"]:
        cell = COLLISION["cells"][f"gather{size}"]
        assert cell["size"] == size
        assert cell["ok_count"] == 1 and cell["error_count"] == size - 1
        assert cell["error_class"] == "InterfaceError"
        assert cell["error_message"] == GUARD
        assert cell["error_sqlstate"] == "None"
        assert cell["winner"] == 0 and cell["winner_every_run"] is True
        assert cell["next_query"] == 1 and cell["identical_runs"] == 5
        assert cell["error_us"]["n"] == (size - 1) * 5
        assert cell["error_us"]["min"] <= cell["error_us"]["median"] <= cell["error_us"]["max"]
        assert cell["ok_ms"]["median"] >= 190


def test_collision_call_forms_all_hit_the_same_guard():
    forms = [key for key in COLLISION["cells"] if key != "" and "then" in key]
    forms += ["cursor_first", "transaction_begin"]
    assert len(forms) == 11
    for key in forms:
        cell = COLLISION["cells"][key]
        assert cell["second_kind"] == "error"
        assert cell["error_class"] == "InterfaceError"
        assert cell["error_message"] == GUARD
        assert cell["first_ok"] is True
        assert cell["next_query"] == 1
        assert cell["identical_runs"] == 5
        assert cell["second_us"]["n"] == 5


def test_collision_counter_and_roundtrip():
    hits = COLLISION["hits"]
    assert hits["gather"] == 5 and hits["rows_reached"] == 1
    assert hits["ok"] == 1 and hits["interface"] == 4
    assert hits["rows_every_run"] is True
    assert COLLISION["meta"]["roundtrip_us"]["median"] > 0


def test_cancel_cells():
    cells = CANCEL["cells"]
    assert CANCEL["meta"]["cells"] == 9 and CANCEL["meta"]["runs_each"] == 5
    assert cells["cancel_await_next"]["cancelled"] == "CancelledError"
    assert cells["cancel_await_next"]["next_kind"] == "ok"
    immediate = cells["cancel_no_await_immediate"]
    assert immediate["immediate"]["kind"] == "error"
    assert immediate["immediate"]["class"] == "InterfaceError"
    assert immediate["immediate"]["message"] == GUARD
    assert immediate["after_yield_1ms"]["kind"] == "ok"
    poll = cells["cancel_no_await_poll"]
    assert poll["errors_summary"]["median"] == 1 and poll["attempts_summary"]["median"] == 2
    assert poll["window_ms_summary"]["median"] > 0
    busy = cells["cancel_busy_retry"]
    assert busy["attempts"] == busy["errors"] >= 1000
    assert busy["after_yield_1ms"]["kind"] == "ok"
    for key in ("wait_for_next", "timeout_param_next", "asyncio_timeout_next"):
        assert cells[key]["raised"] == "TimeoutError"
        assert cells[key]["next_kind"] == "ok"
        assert 90 <= cells[key]["first_ms_summary"]["median"] <= 140
    for key in ("timeout_in_tx", "cancel_in_tx"):
        inside = cells[key]["inside_tx"]
        assert inside["class"] == "InFailedSQLTransactionError"
        assert inside["sqlstate"] == "25P02"
        assert cells[key]["after"] == 1


def test_pool_cells():
    cells = POOL["cells"]
    assert POOL["meta"]["cells"] == 11 and POOL["meta"]["runs_each"] == 5
    for key, size in (("proxy_gather2", 2), ("proxy_gather5", 5)):
        assert cells[key]["ok_count"] == 1 and cells[key]["error_count"] == size - 1
        assert cells[key]["error_message"] == GUARD and cells[key]["after"] == 1
    busy = cells["release_while_busy"]
    assert busy["release"]["class"] == "InterfaceError"
    assert busy["release"]["message"] == GUARD
    assert busy["task"]["class"] == "ConnectionDoesNotExistError"
    assert busy["task"]["sqlstate"] == "08003"
    assert busy["after"] == 1
    released = cells["use_after_release"]
    assert released["second"]["message"] == (
        "cannot call Connection.fetchval(): connection has been released back to the pool")
    assert released["double_release"] == "no-error"
    assert cells["exit_with_task"]["task"]["message"] == released["second"]["message"]
    assert "Pool.release() received invalid connection" in cells["wrong_pool_release"]["release"]["message"]
    assert cells["pool_level_default"]["results"] == ["a", "b"]
    assert cells["pool_level_max1"]["results"] == ["a", "b"]
    assert (cells["pool_level_max1"]["_summary_elapsed_ms"]["median"]
            > 1.5 * cells["pool_level_default"]["_summary_elapsed_ms"]["median"])
    assert cells["acquire_timeout"]["second"]["class"] == "TimeoutError"
    assert cells["closed_raw"]["second"]["message"] == "connection is closed"
    assert cells["closed_pool"]["second"]["message"] == "pool is closed"


def test_others_record():
    assert OTHERS["meta"]["cells"] == 4 and OTHERS["meta"]["runs_each"] == 5
    cells = OTHERS["cells"]
    assert cells["pool_closing"]["second"]["class"] == "InterfaceError"
    assert cells["pool_closing"]["second"]["message"] == "pool is closing"
    assert cells["pool_closing"]["closing_while"] is True
    assert cells["underlying_closed"]["second"]["message"] == (
        "cannot call PreparedStatement.fetch(): the underlying connection is closed")
    assert cells["underlying_closed"]["resource"] == "PreparedStatement"
    assert cells["pool_initializing"]["second"]["message"] == (
        "pool is being initialized in another task")
    assert cells["pool_initializing"]["initializing_while"] is True
    assert cells["cursor_outside_transaction"]["second"]["class"] == "NoActiveSQLTransactionError"
    assert cells["cursor_outside_transaction"]["second"]["message"] == (
        "cursor cannot be created outside of a transaction")
    assert cells["cursor_outside_transaction"]["second"]["sqlstate"] == "25P01"
    assert cells["cursor_outside_transaction"]["inside_transaction"] == [1]
    for key, cell in cells.items():
        assert cell["identical_runs"] == 5, key
        assert cell["second"]["kind"] == "error", key
        assert cell["second_us"]["n"] == 5, key
        assert cell["second"]["sqlstate"] in (None, "25P01"), key


def test_spread_record():
    meta = SPREAD["meta"]
    assert meta["cells"] == 22 and meta["sessions"] == 5 and meta["runs_each"] == 5
    assert meta["runs_total"] == 25 and len(SPREAD["cells"]) == 22
    for name, cell in SPREAD["cells"].items():
        assert cell["min"] <= cell["median"] <= cell["max"], name
        assert cell["min"] <= cell["session_low"] <= cell["session_high"] <= cell["max"], name
        assert cell["runs"] == 25 and cell["sessions"] == 5, name
    assert SPREAD["cells"]["gather2_error_us"]["median"] > \
        SPREAD["cells"]["gather5_error_us"]["median"]
    assert meta["form_fastest"] == "form_fetch_then_fetchval_us"
    assert meta["form_slowest"] == "form_execute_then_fetchval_us"
    assert meta["form_fastest_us"] == SPREAD["cells"][meta["form_fastest"]]["median"]


def test_module_record():
    assert MODULE["constants"] == {"rules": 11, "kinds": 15}
    assert all(record["matches"] for record in MODULE["classifications"].values())
    assert len(MODULE["classifications"]) == 11
    demo = MODULE["demo"]
    assert demo["gather"] == 5 and demo["sleep_ms"] == 50
    assert demo["plain_ok"] == 1 and demo["plain_interface"] == 4
    assert demo["guarded_ok"] == 5 and demo["guarded_error"] == 0
    assert demo["guarded_ms"] >= 200
    assert len(demo["values"]) == 5
    assert MODULE["unknown_kind"] == "other"
    assert MODULE["measured_explains"]["aborted-transaction"]["sqlstate"] == "25P02"
    assert MODULE["measured_explains"]["timeout"]["kind"] == "timeout"
    assert MODULE["measured_explains"]["cancelled"]["kind"] == "cancelled"
    assert "another-operation" in MODULE["cli"]["text"]["stdout"]
    assert '"kind": "closed"' in MODULE["cli"]["json"]["stdout"]


def test_timing_record():
    meta = TIMING["meta"]
    assert meta["cells"] == 6 and meta["sessions"] == 5 and meta["rounds_each"] == 9
    assert meta["runs_total"] == 6 * 5 * 9 == 270
    for name, cell in TIMING["cells"].items():
        assert cell["min_us"] <= cell["median_us"] <= cell["max_us"], name
        assert cell["session_low_us"] <= cell["session_high_us"], name
        assert cell["rounds"] == 45 and cell["calls_per_s"] > 0
    assert TIMING["cells"]["busy_error_us"]["median_us"] < TIMING["cells"]["select1_us"]["median_us"]
    assert TIMING["cells"]["classify_us"]["median_us"] < 2
    assert TIMING["cells"]["pool_select1_us"]["median_us"] > TIMING["cells"]["select1_us"]["median_us"]


def test_sources_and_pre_publication_records():
    assert SOURCES["total"] == SOURCES["verified"] == 38
    assert SOURCES["docs_total"] == 8 and SOURCES["source_total"] == 30
    assert SOURCES["missing"] == []
    assert PRE["total_posts"] == 92
    assert PRE["core_hits"] == []
    assert PRE["slug_collision"] is False and PRE["title_collision"] is False
    assert PRE["new_title_chars"] == 67


def test_layers_record():
    meta = LAYERS["meta"]
    assert meta["form_cells"] == 11 and meta["extra_cells"] == 6 and meta["runs_each"] == 5
    assert meta["atomic_forms"] == 7 and meta["protocol_forms"] == 4
    assert len(LAYERS["forms"]) == 11 and len(LAYERS["extra"]) == 6
    for key, cell in LAYERS["forms"].items():
        assert cell["layer"] in ("_Atomic.__enter__", "Protocol._check_state"), key
        assert cell["via"].startswith(("connection.py:2704", "protocol.pyx:737")), key
        assert cell["identical_runs"] == 5, key
        assert cell["error_message"] == GUARD, key
    protocol = [key for key, cell in LAYERS["forms"].items()
                if cell["layer"] == "Protocol._check_state"]
    assert protocol == ["execute_then_fetchval", "fetchval_then_execute", "cursor_first",
                        "transaction_begin"]
    assert LAYERS["extra"]["execute_args_then_execute_args"]["layer"] == "_Atomic.__enter__"
    assert LAYERS["extra"]["execute_noargs_then_execute_noargs"]["layer"] == "Protocol._check_state"
    assert LAYERS["release"]["layer"] == "Protocol._check_state"
    assert LAYERS["release"]["task_sqlstate"] == "08003"


def test_proxy_lock_record():
    assert PROXY_LOCK["meta"]["runs"] == 5 and PROXY_LOCK["meta"]["tasks"] == 5
    proxy = PROXY_LOCK["proxy"]
    assert proxy["weakref_class"] == proxy["v2_class"] == "TypeError"
    assert proxy["v2_message"] == proxy["weakref_message"] == (
        "cannot create weak reference to 'PoolConnectionProxy' object")
    assert proxy["ok_count"] == 5 and proxy["error_count"] == 0 and proxy["pinned_after"] == 0
    assert proxy["identical_runs"] == 5
    connect = PROXY_LOCK["connect"]
    assert connect["ok_count"] == 5 and connect["error_count"] == 0
    assert connect["identical_runs"] == 5


def test_cancel_wait_record():
    meta = CANCEL_WAIT["meta"]
    assert meta["sessions"] == 5 and meta["runs_each"] == 5 and meta["runs_total"] == 25
    cells = CANCEL_WAIT["cells"]
    assert cells["await_ms"]["median"] < 1.0
    assert cells["first_next_ms"]["median"] > 10 * cells["baseline_us"]["median"] / 1000.0
    assert cells["second_next_us"]["median"] < cells["first_next_ms"]["median"] * 1000.0
    flags = CANCEL_WAIT["flags"]
    assert flags["cancelling_after_await_true"] == flags["runs"] == 25
    assert flags["cancelling_after_next_false"] == 25
    assert flags["cancelling_after_yield_true"] == 25
    assert flags["cancelled"] == "CancelledError" and flags["first_value"] == 1


def test_proxy_context_record():
    assert PROXY_CONTEXT["meta"] == {"runs": 5, "cells": 2}
    v3 = PROXY_CONTEXT["cells"]["v3"]
    assert v3["exc_class"] == "DivisionByZeroError"
    assert v3["context_class"] == "TypeError"
    assert v3["context_message"] == (
        "cannot create weak reference to 'PoolConnectionProxy' object")
    assert v3["context_is_weakref_typeerror"] is True
    assert v3["identical_runs"] == 5 and v3["context_none_runs"] == 0
    fixed = PROXY_CONTEXT["cells"]["fixed"]
    assert fixed["context_class"] is None and fixed["context_message"] is None
    assert fixed["context_none_runs"] == 5 and fixed["identical_runs"] == 5
    assert fixed["after_all_one"] is True
    assert fixed["pinned_after"] == [0] * 5 and fixed["locks_after"] == [0] * 5
