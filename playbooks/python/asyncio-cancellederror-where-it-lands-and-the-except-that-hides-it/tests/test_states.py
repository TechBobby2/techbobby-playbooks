"""The twelve explain() rows of Table 10: derived from 02_cells.json, one per non-'other' gate.

The states are not typed in the test or in the probe. sandbox/measured_states.py reads every
row from the measured cell record, and these tests check that the recorded 07_module.json is
exactly explain() of that state and that the twelve rows cover the twelve real gates 1:1.
"""
from __future__ import annotations

import json
import pathlib

import cancelscope
import measured_states

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CELLS = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))["cells"]
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))

EXPECTED = {
    "unhandled_cancel": "unhandled-cancel",
    "reraised_cancel": "reraised-cancel",
    "swallowed_cancel": "swallowed-cancel",
    "uncancel_kept": "uncancel-kept",
    "timeout_elapsed": "timeout-elapsed",
    "timeout_swallowed": "timeout-swallowed",
    "wait_for_late_result": "wait-for-late-result",
    "shield_orphan": "shield-orphan",
    "gather_children_cancelled": "gather-children-cancelled",
    "gather_propagated": "gather-propagated",
    "group_exception": "group-exception",
    "destroyed_pending": "destroyed-pending",
}


def test_twelve_rows_cover_every_gate_once():
    assert len(EXPECTED) == 12
    assert list(EXPECTED) == list(measured_states.ROWS)
    assert set(EXPECTED.values()) == set(cancelscope.GATES) - {"other"}
    assert len(set(EXPECTED.values())) == 12


def test_every_state_comes_from_a_measured_cell():
    entries = measured_states.entries(CELLS)
    assert list(entries) == list(EXPECTED)
    for name, entry in entries.items():
        cell = CELLS[entry["cell"]]
        assert entry["state"]["cancelled"] == cell.get("cancelled"), name
        assert entry["state"]["cancelling"] == cell.get("cancelling", 0), name
        assert entry["state"]["returned"] == (cell["outcome"] == "returned"), name
        assert cell["identical_runs"] == cell["runs"] == 5, name
        assert MODULE["explain_cells"][name] == entry["cell"], name
        assert MODULE["explain_states"][name] == entry["state"], name


def test_recorded_rows_are_explain_of_their_measured_state():
    entries = measured_states.entries(CELLS)
    assert set(MODULE["explains"]) == set(EXPECTED)
    for name, entry in entries.items():
        live = cancelscope.explain(cancelscope.from_text(entry["text"]), entry["state"])
        assert live["gate"] == EXPECTED[name], name
        assert live["action"] == cancelscope.GATES[EXPECTED[name]], name
        assert MODULE["explains"][name] == live, name


def test_measured_cell_facts_agree_with_the_gate():
    entries = measured_states.entries(CELLS)
    swallow = CELLS["swallow_bare_except"]
    assert swallow["outcome"] == "returned" and swallow["cancelled"] is False \
        and swallow["cancelling"] == 1
    assert entries["swallowed_cancel"]["state"]["returned"] is True
    kept = CELLS["catch_uncancel_return"]
    assert kept["outcome"] == "returned" and kept["cancelling"] == 0
    assert entries["uncancel_kept"]["state"]["cancelling"] == 0
    assert CELLS["timeout_cm_expired"]["outcome"] == "TimeoutError"
    assert CELLS["taskgroup_one_fails"]["outcome"] == "ExceptionGroup"
    assert CELLS["destroyed_pending"]["outcome"] == "warning"
    assert entries["group_exception"]["text"] == CELLS["taskgroup_one_fails"]["msg"]
    assert entries["destroyed_pending"]["text"] == CELLS["destroyed_pending"]["message"]


def test_from_task_scenarios_recorded_in_module_probe():
    probe = MODULE["from_task"]
    assert probe["cancelled"] == {"cancelled": True, "cancelling": 1, "returned": False,
                                  "scope": "", "gate": "unhandled-cancel"}
    assert probe["swallowed"] == {"cancelled": False, "cancelling": 1, "returned": True,
                                  "scope": "", "gate": "swallowed-cancel"}
    assert probe["uncancelled"] == {"cancelled": False, "cancelling": 0, "returned": True,
                                    "scope": "", "gate": "uncancel-kept"}
    assert probe["reraised"]["gate"] == "reraised-cancel"
    assert probe["reraised"]["reraised"] is True
    assert probe["shield"]["gate"] == "shield-orphan"
    assert probe["future"] == {"cancelled": True, "cancelling": 0, "returned": False,
                               "scope": "", "gate": "unhandled-cancel"}
    assert "pending" in probe["pending_error"]
