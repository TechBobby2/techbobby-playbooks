"""A live re-run of a few recorded rules on the host that runs the tests.

The recorded numbers come from one host (CPython 3.12.16). Here the assertions are the
rules the playbook states: a dict raises RuntimeError: dictionary changed size during
iteration on add or delete, a same-size delete-plus-add ends in dictionary keys changed
during iteration, a five-item set that swaps one element per visit runs ten times and stays
at five, OrderedDict, deque and set name themselves in the message, a list that removes the
current item visits three of five, the quick fix switches the script from exit 1 to exit 0,
mutate_driver.py reproduces six recorded cells in a fresh child interpreter,
dictloop.py's snapshot helpers keep the loop off the dict, and LockedDict.swap() overwrites
an existing new_key at the cost of one entry.
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import subprocess
import sys

import pytest

import dictloop

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"


def _env(**extra: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env.update(extra)
    return env


def _run(args: list[str], **extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=60,
                          env=_env(**extra))


def test_live_title_message_on_add_and_delete():
    added = {"k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4}
    with pytest.raises(RuntimeError) as exc:
        for key in added:
            added[f"n{key}"] = 1
    assert str(exc.value) == "dictionary changed size during iteration"
    removed = {"k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4}
    with pytest.raises(RuntimeError) as exc:
        for key in removed:
            del removed[key]
    assert str(exc.value) == "dictionary changed size during iteration"


def test_live_same_size_swap_raises_the_keys_changed_message():
    d = {"k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4}
    visits = 0
    with pytest.raises(RuntimeError) as exc:
        for key in d:
            visits += 1
            del d[key]
            d[f"n{visits}"] = 1
    assert visits == 5
    assert str(exc.value) == "dictionary keys changed during iteration"


def test_live_set_swap_runs_ten_times_and_stays_at_five():
    script = (
        "values = {'v0', 'v1', 'v2', 'v3', 'v4'}\n"
        "visits = 0\n"
        "for item in values:\n"
        "    visits += 1\n"
        "    values.remove(item)\n"
        "    values.add(f'n{visits}')\n"
        "print(visits, len(values), sorted(values))\n"
    )
    done = _run([sys.executable, "-c", script], PYTHONHASHSEED="0")
    assert done.returncode == 0, done.stderr[-300:]
    assert done.stdout.strip() == "10 5 ['n10', 'n5', 'n6', 'n7', 'n9']"


def test_live_ordereddict_deque_and_set_messages():
    od = collections.OrderedDict([("k0", 0), ("k1", 1), ("k2", 2), ("k3", 3), ("k4", 4)])
    visits = 0
    with pytest.raises(RuntimeError) as exc:
        for key in od:
            visits += 1
            del od[key]
            od[f"n{visits}"] = 1
    assert visits == 1
    assert str(exc.value) == "OrderedDict mutated during iteration"
    dq = collections.deque([0, 1, 2, 3, 4])
    with pytest.raises(RuntimeError) as exc:
        for _item in dq:
            dq.append("n")
    assert str(exc.value) == "deque mutated during iteration"
    st = {"v0", "v1", "v2", "v3", "v4"}
    with pytest.raises(RuntimeError) as exc:
        for _item in st:
            st.add("n1")
    assert str(exc.value) == "Set changed size during iteration"


def test_live_list_delete_skips_and_keeps_the_tail():
    items = [0, 1, 2, 3, 4]
    visits = 0
    for item in items:
        visits += 1
        items.remove(item)
    assert visits == 3
    assert items == [1, 3]


def test_live_quick_fix_before_and_after():
    before = _run([sys.executable, str(SANDBOX / "snippet_before.py")])
    assert before.returncode == 1
    assert before.stderr.strip().splitlines()[-1] == (
        "RuntimeError: dictionary changed size during iteration")
    after = _run([sys.executable, str(SANDBOX / "snippet_after.py")])
    assert after.returncode == 0
    assert after.stdout.strip() == "sessions left: ['a1', 'c3']"
    clean = _run([sys.executable, str(SANDBOX / "snippet_before_clean.py")])
    assert clean.returncode == 0
    assert clean.stdout.strip() == "sessions left: ['a1', 'b2', 'c3', 'd4']"


def test_live_mutate_driver_reproduces_recorded_cells():
    expected = {
        ("dict", "add"): ("RuntimeError", "dictionary changed size during iteration", 1),
        ("dict", "swap"): ("RuntimeError", "dictionary keys changed during iteration", 5),
        ("set", "swap"): ("returned", "", 10),
        ("OrderedDict", "swap"): ("RuntimeError", "OrderedDict mutated during iteration", 1),
        ("deque", "add"): ("RuntimeError", "deque mutated during iteration", 1),
        ("list", "delete"): ("returned", "", 3),
    }
    for (container, mutation), (outcome, message, visits) in expected.items():
        done = _run([sys.executable, str(SANDBOX / "mutate_driver.py"), container, mutation],
                    PYTHONHASHSEED="0")
        assert done.returncode == 0, done.stderr[-300:]
        row = json.loads(done.stdout)
        assert row["outcome"] == outcome, (container, mutation)
        assert row["message"] == message, (container, mutation)
        assert row["visits"] == visits, (container, mutation)


def test_live_dictloop_helpers_keep_the_loop_off_the_dict():
    d = {"a": 1, "b": 2, "c": 3}
    for key in dictloop.keys(d):
        if key == "a":
            del d[key]
    assert d == {"b": 2, "c": 3}
    assert dictloop.items({"a": 1}) == [("a", 1)]
    d2 = {"a": 1, "b": 2, "c": 3}
    assert dictloop.drop_where(d2, lambda k, v: v % 2 == 1) == ["a", "c"]
    assert d2 == {"b": 2}
    d3 = {"a": 1, "b": 2}
    assert dictloop.rewrite_where(d3, lambda k, v: True, lambda k, v: v * 10) == 2
    assert d3 == {"a": 10, "b": 20}
    assert dictloop.pop_all({"a": 1, "b": 2}) == [("b", 2), ("a", 1)]
    d4 = {"a": 1, "b": 2}
    with pytest.raises(RuntimeError):
        for key in d4:
            del d4[key]


def test_live_swap_overwriting_an_existing_key_drops_the_size_by_one():
    locked = dictloop.LockedDict({"a": 1, "b": 2, "c": 3})
    assert locked.swap("a", "c", 30) == 1
    assert len(locked) == 2
    assert locked.snapshot() == {"b": 2, "c": 30}
    with pytest.raises(TypeError):
        locked.swap("b", ["unhashable"], 0)
    assert locked.snapshot() == {"b": 2, "c": 30}
    with pytest.raises(KeyError):
        locked.swap("missing", "z", 0)
    assert locked.snapshot() == {"b": 2, "c": 30}
