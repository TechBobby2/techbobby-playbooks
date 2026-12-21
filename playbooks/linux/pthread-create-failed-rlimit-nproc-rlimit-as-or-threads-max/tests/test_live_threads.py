"""A live check on this host: six light cells re-run and compared with the record.

The address-space cells stop at the division of the cap by the per-thread cost, and that
division starts from the process's VmSize before the cell runs. The recorded host began
at 17,308 kB; another Linux host starts somewhere else, so the expected count here is
computed from the base this run measured and the per-thread cost the record holds.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKER = ROOT / "probes" / "worker.py"
RECORD = json.loads((ROOT / "results" / "02_cells.json").read_text(encoding="utf-8"))["cells"]


from cells import BY_NAME


def run_worker(name: str) -> dict:
    env = dict(os.environ)
    arena = BY_NAME[name].get("arena_max")
    if arena is None:
        env.pop("MALLOC_ARENA_MAX", None)
    else:
        env["MALLOC_ARENA_MAX"] = str(arena)
    done = subprocess.run([sys.executable, str(WORKER), name], env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-300:]
    return json.loads([row for row in done.stdout.splitlines()
                       if row.strip().startswith("{")][-1])


def expected_as_count(name: str, live: dict) -> int:
    """Threads the cap fits from this run's base VmSize and the recorded per-thread cost."""
    base = live["vmsize_kb_before"]
    if name == "as_128m_stack_8m":
        return (128 * 1024 - base) // (8 * 1024 + 20)
    if name == "as_128m_stack_1m":
        return (128 * 1024 - base) // (1024 + 20)
    if name == "as_256m_arena_max2_8m":
        return (256 * 1024 - 64 * 1024 - base) // (8 * 1024 + 20)
    raise KeyError(name)


@pytest.mark.parametrize("name", ["nproc_32", "as_128m_stack_8m", "as_128m_stack_1m",
                                  "control_stack_16k", "as_256m_arena_max2_8m",
                                  "cost_8m_arena2"])
def test_live_cell_keeps_its_recorded_answer(name):
    live = run_worker(name)
    recorded = RECORD[name]["runs"][0]
    if name == "nproc_32":
        # The per-UID count includes whatever else the user runs right now, so the live
        # created count must follow the same rule as the record rather than a fixed number.
        assert live["created"] == max(0, 32 - live["uid_threads_before"])
        assert live["uid_threads_after"] == max(32, live["uid_threads_before"])
    elif name == "as_128m_stack_1m":
        # The recorded 1 MB cell's VmSize grew about 1.2 kB per thread above the 1,044 kB
        # the module divides by, so another host can land one thread either side.
        assert abs(live["created"] - expected_as_count(name, live)) <= 1
    elif name in ("as_128m_stack_8m", "as_256m_arena_max2_8m"):
        assert live["created"] == expected_as_count(name, live)
    elif name == "control_stack_16k":
        assert live["created"] == recorded["created"]
        assert live["action"] == "rejected"
        assert live["action_error_type"] == "ValueError"
        assert live["action_error_message"] == recorded["action_error_message"]
    else:
        assert live["created"] == recorded["created"]
    assert live.get("error_type") == recorded.get("error_type")
    assert live.get("error_message") == recorded.get("error_message")


def test_live_arena_cells_keep_their_heap_counts():
    cap2 = run_worker("as_256m_arena_max2_8m")
    assert cap2["created"] == expected_as_count("as_256m_arena_max2_8m", cap2)
    assert cap2["arena_heaps_after"] == 1
    cost2 = run_worker("cost_8m_arena2")
    assert cost2["created"] == 10 and cost2["arena_heaps_after"] == 1
    assert cost2["delta_per_thread_kb"] == 14765.6


def test_live_pthread_create_returns_eagain_at_the_ceiling():
    live = run_worker("path_pthread_ctypes")
    assert live["created"] == max(0, 32 - live["uid_threads_before"])
    assert live["uid_threads_after"] == max(32, live["uid_threads_before"])
    assert live["pthread_return"] == 11
