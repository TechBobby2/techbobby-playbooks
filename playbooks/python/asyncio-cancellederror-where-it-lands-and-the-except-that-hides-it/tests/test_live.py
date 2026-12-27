"""A live re-run of the cancellation cells the article records."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("probe02", ROOT / "probes" / "02_cells.py")
probe02 = importlib.util.module_from_spec(_spec)
sys.modules["probe02"] = probe02
_spec.loader.exec_module(probe02)

RECORDED = json.loads((ROOT / "results" / "02_cells.json").read_text(encoding="utf-8"))["cells"]
BY_NAME = {cell["name"]: cell for cell in probe02.CELLS}


def test_delivery_and_swallow_live():
    for name in ("cancel_during_sleep", "cancel_before_start", "cancel_after_done",
                 "swallow_bare_except", "swallow_base_exception", "catch_exception_only",
                 "catch_reraise", "catch_uncancel_return", "catch_uncancel_reraise",
                 "swallow_keep_waiting"):
        record = probe02.run_cell(BY_NAME[name]["fn"])
        assert record["ok"] is True, name
        for key in ("outcome", "cancelled", "cancelling", "returned_value", "cancel_ret",
                    "cleanup", "pending_after_50ms", "cancelling_after_50ms"):
            if key in RECORDED[name]:
                assert record.get(key) == RECORDED[name][key], (name, key)


def test_scope_cells_live():
    for name in ("timeout_cm_expired", "timeout_cm_swallow", "timeout_cm_expired",
                 "wait_for_timeout", "wait_for_inner_swallows", "shield_outer_cancel",
                 "gather_outer_cancel", "gather_child_cancelled", "gather_one_fails",
                 "taskgroup_one_fails", "taskgroup_child_self_cancel", "destroyed_pending"):
        record = probe02.run_cell(BY_NAME[name]["fn"])
        assert record["ok"] is True, name
        for key in ("outcome", "cancelled", "cancelling", "returned_value", "sub_count",
                    "siblings_cancelled", "inner_cancelled_now", "inner_finished_later",
                    "sibling_cancelled", "first_cancelled", "second_cancelled",
                    "child_cancelled", "message", "warning_count"):
            if key in RECORDED[name]:
                assert record.get(key) == RECORDED[name][key], (name, key)
