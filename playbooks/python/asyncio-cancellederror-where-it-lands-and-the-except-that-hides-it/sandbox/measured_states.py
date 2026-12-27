"""The twelve measured states explain() is checked against, built from results/02_cells.json.

explain() takes an exception line and the state a finished task reported. Every row of
Table 10 is read from its measured cell record instead of being typed out by hand:
cancelled and cancelling come from the cell's own fields and returned is
(cell["outcome"] == "returned"). Two inputs cannot be read from a cell and are listed here as
structural facts of the scenario: scope (the helper around the await) and reraised (whether
the handler re-raised).
"""
from __future__ import annotations

CANCELLED_LINE = "asyncio.exceptions.CancelledError"

# explain() name -> (cell in 02_cells.json, fixed line or None, scope, reraised)
ROWS = {
    "unhandled_cancel": ("cancel_during_sleep", CANCELLED_LINE, "", None),
    "reraised_cancel": ("catch_reraise", CANCELLED_LINE, "", True),
    "swallowed_cancel": ("swallow_bare_except", CANCELLED_LINE, "", None),
    "uncancel_kept": ("catch_uncancel_return", CANCELLED_LINE, "", None),
    "timeout_elapsed": ("timeout_cm_expired", "TimeoutError", "", None),
    "timeout_swallowed": ("timeout_cm_swallow", CANCELLED_LINE, "timeout", None),
    "wait_for_late_result": ("wait_for_inner_swallows", CANCELLED_LINE, "wait_for", None),
    "shield_orphan": ("shield_outer_cancel", CANCELLED_LINE, "shield", None),
    "gather_children_cancelled": ("gather_outer_cancel", CANCELLED_LINE, "gather", None),
    "gather_propagated": ("gather_child_cancelled", None, "gather-child", None),
    "group_exception": ("taskgroup_one_fails", None, "", None),
    "destroyed_pending": ("destroyed_pending", None, "", None),
}


def line_text(name: str, cell: dict) -> str:
    """The traceback or log line this cell's exception or warning produces."""
    fixed = ROWS[name][1]
    if fixed is not None:
        return fixed
    if name == "gather_propagated":
        message = cell.get("msg", "")
        return CANCELLED_LINE + (": " + message if message else "")
    return cell.get("msg") or cell.get("message") or ""


def state_from_cell(cell: dict, scope: str = "", reraised: bool | None = None) -> dict:
    """The state dict explain() expects, read from one measured cell record."""
    state = {
        "cancelled": cell.get("cancelled"),
        "cancelling": cell.get("cancelling", 0),
        "returned": cell.get("outcome") == "returned",
    }
    if scope:
        state["scope"] = scope
    if reraised is not None:
        state["reraised"] = bool(reraised)
    return state


def entries(cells: dict) -> dict[str, dict]:
    """name -> {"cell", "text", "state"} for the twelve rows, in table order."""
    out: dict[str, dict] = {}
    for name, (cell_name, _fixed, scope, reraised) in ROWS.items():
        cell = cells[cell_name]
        out[name] = {
            "cell": cell_name,
            "text": line_text(name, cell),
            "state": state_from_cell(cell, scope, reraised),
        }
    return out
