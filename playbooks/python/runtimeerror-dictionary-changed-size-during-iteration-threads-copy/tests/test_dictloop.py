from __future__ import annotations

import collections
import sys
import threading
import types

import pytest

import dictloop


def test_keys_returns_a_list_copy():
    d = {"a": 1, "b": 2}
    snapshot = dictloop.keys(d)
    assert snapshot == ["a", "b"] and isinstance(snapshot, list)
    d["c"] = 3
    assert snapshot == ["a", "b"]


def test_items_returns_a_list_of_pairs():
    d = {"a": 1, "b": 2}
    snapshot = dictloop.items(d)
    assert snapshot == [("a", 1), ("b", 2)] and isinstance(snapshot, list)


def test_drop_where_deletes_matching_keys_and_returns_them():
    d = {"a": 1, "b": 2, "c": 3}
    removed = dictloop.drop_where(d, lambda k, v: v % 2 == 1)
    assert d == {"b": 2}
    assert removed == ["a", "c"]


def test_drop_where_on_an_empty_dict():
    assert dictloop.drop_where({}, lambda k, v: True) == []


def test_drop_where_can_empty_the_dict():
    d = {"a": 1, "b": 2}
    assert dictloop.drop_where(d, lambda k, v: True) == ["a", "b"]
    assert d == {}


def test_drop_where_accepts_a_defaultdict():
    d = collections.defaultdict(int, {"x": 1, "y": 2})
    assert dictloop.drop_where(d, lambda k, v: v == 1) == ["x"]


def test_rewrite_where_changes_values_in_place():
    d = {"a": 1, "b": 2, "c": 3}
    changed = dictloop.rewrite_where(d, lambda k, v: v > 1, lambda k, v: v * 10)
    assert d == {"a": 1, "b": 20, "c": 30}
    assert changed == 2


def test_rewrite_where_keeps_the_key_set():
    d = {"a": 1, "b": 2}
    keys_before = list(d)
    dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v + 1)
    assert list(d) == keys_before and len(d) == 2


def test_pop_all_is_lifo_and_empties_the_dict():
    d = {"a": 1, "b": 2, "c": 3}
    assert dictloop.pop_all(d) == [("c", 3), ("b", 2), ("a", 1)]
    assert d == {}


def test_locked_dict_set_get_len_delete():
    locked = dictloop.LockedDict({"a": 1})
    locked.set("b", 2)
    assert len(locked) == 2 and locked.get("b") == 2
    assert locked.get("missing", "none") == "none"
    locked.delete("a")
    assert locked.keys() == ["b"]


def test_locked_dict_missing_delete_raises_keyerror():
    locked = dictloop.LockedDict()
    with pytest.raises(KeyError):
        locked.delete("missing")


def test_locked_snapshot_is_independent():
    locked = dictloop.LockedDict({"a": 1})
    snap = locked.snapshot()
    snap["b"] = 2
    assert locked.keys() == ["a"]


def test_locked_dict_survives_concurrent_writers_and_snapshots():
    shared = dictloop.LockedDict()
    errors: list[str] = []
    done = threading.Event()
    sizes: list[int] = []

    def writer(prefix: str) -> None:
        try:
            for i in range(500):
                shared.set(f"{prefix}{i}", i)
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    def reader() -> None:
        try:
            while not done.is_set():
                sizes.append(len(shared.snapshot()))
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    reader_thread = threading.Thread(target=reader)
    writers = [threading.Thread(target=writer, args=("a",)),
               threading.Thread(target=writer, args=("b",))]
    reader_thread.start()
    for thread in writers:
        thread.start()
    for thread in writers:
        thread.join(timeout=30)
    done.set()
    reader_thread.join(timeout=30)
    assert not errors
    assert len(shared) == 1000
    assert sizes == sorted(sizes) and max(sizes) <= 1000


def test_empty_containers_return_empty_results():
    d: dict = {}
    assert dictloop.keys(d) == [] and dictloop.items(d) == []
    assert dictloop.drop_where(d, lambda k, v: True) == []
    assert dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v) == 0
    assert dictloop.pop_all(d) == [] and d == {}
    locked = dictloop.LockedDict()
    assert len(locked) == 0 and not locked
    assert locked.keys() == [] and locked.snapshot() == {}
    assert locked.get("missing") is None and locked.get("missing", "fallback") == "fallback"


def test_keys_and_items_are_fresh_lists():
    d = {"a": 1, "b": 2}
    keys = dictloop.keys(d)
    pairs = dictloop.items(d)
    assert isinstance(keys, list) and isinstance(pairs, list)
    assert all(isinstance(pair, tuple) for pair in pairs)
    keys.append("c")
    pairs.append(("c", 3))
    assert list(d) == ["a", "b"]


def test_nested_dict_snapshot_is_shallow():
    d = {"a": {"x": 1}, "b": {"y": 2}}
    keys = dictloop.keys(d)
    pairs = dictloop.items(d)
    d["a"]["x"] = 99
    d["c"] = {"z": 3}
    assert keys == ["a", "b"]
    assert len(pairs) == 2 and all(key != "c" for key, _ in pairs)
    assert pairs[0][1] is d["a"] and pairs[0][1] == {"x": 99}


def test_defaultdict_reads_do_not_call_the_default_factory():
    d = collections.defaultdict(list, {"a": [1], "b": [2]})
    assert dictloop.keys(d) == ["a", "b"]
    assert dictloop.items(d) == [("a", [1]), ("b", [2])]
    assert len(d) == 2 and d.default_factory is list and "missing" not in d


def test_defaultdict_drop_and_rewrite_keep_the_factory():
    d = collections.defaultdict(int, {"x": 1, "y": 2, "z": 3})
    assert dictloop.drop_where(d, lambda k, v: v == 1) == ["x"]
    assert dictloop.rewrite_where(d, lambda k, v: v > 2, lambda k, v: v * 10) == 1
    assert list(d.items()) == [("y", 2), ("z", 30)]
    assert d.default_factory is int


def test_ordereddict_keeps_order_across_helpers():
    d = collections.OrderedDict([("b", 2), ("a", 1), ("c", 3)])
    assert dictloop.keys(d) == ["b", "a", "c"]
    assert dictloop.drop_where(d, lambda k, v: v == 2) == ["b"]
    assert dictloop.rewrite_where(d, lambda k, v: v < 2, lambda k, v: v + 10) == 1
    assert list(d.items()) == [("a", 11), ("c", 3)]
    assert dictloop.pop_all(d) == [("c", 3), ("a", 11)]
    assert list(d.items()) == []


def test_userdict_works_and_pop_all_follows_mutablemapping_popitem():
    d = collections.UserDict({"a": 1, "b": 2, "c": 3})
    assert dictloop.keys(d) == ["a", "b", "c"]
    assert dictloop.items(d) == [("a", 1), ("b", 2), ("c", 3)]
    assert dictloop.drop_where(d, lambda k, v: v == 1) == ["a"]
    assert dictloop.rewrite_where(d, lambda k, v: v > 2, lambda k, v: v * 10) == 1
    assert list(d.items()) == [("b", 2), ("c", 30)]
    # UserDict inherits MutableMapping.popitem(), which removes the first item, not the last.
    assert dictloop.pop_all(d) == [("b", 2), ("c", 30)]
    assert list(d.items()) == []


def test_mapping_proxy_is_read_only_for_drop_and_rewrite():
    d = types.MappingProxyType({"a": 1, "b": 2})
    assert dictloop.keys(d) == ["a", "b"]
    assert dictloop.items(d) == [("a", 1), ("b", 2)]
    with pytest.raises(TypeError):
        dictloop.drop_where(d, lambda k, v: True)
    with pytest.raises(TypeError):
        dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v + 1)


def test_drop_where_leaves_the_dict_untouched_when_the_predicate_raises():
    d = {"a": 1, "b": 2, "c": 3}

    def predicate(key, value):
        if key == "b":
            raise ValueError("boom")
        return True

    with pytest.raises(ValueError, match="boom"):
        dictloop.drop_where(d, predicate)
    assert d == {"a": 1, "b": 2, "c": 3}


def test_rewrite_where_counts_only_values_that_change():
    d = {"a": 1, "b": 2}
    assert dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v) == 0
    assert d == {"a": 1, "b": 2}
    assert dictloop.rewrite_where(d, lambda k, v: True,
                                  lambda k, v: v + 1 if k == "a" else v) == 1
    assert d == {"a": 2, "b": 2}


def test_rewrite_where_maker_may_add_keys_without_runtime_error():
    d = {"a": 1, "b": 2}

    def make(key, value):
        d[f"new_{key}"] = value
        return value + 1

    assert dictloop.rewrite_where(d, lambda k, v: True, make) == 2
    assert d == {"a": 2, "b": 3, "new_a": 1, "new_b": 2}


def test_locked_dict_from_a_falsy_mapping_keeps_every_item():
    class FalsyMap(dict):
        def __bool__(self):
            return False

    mapping = FalsyMap({"a": 1, "b": 2})
    assert bool(mapping) is False and len(mapping) == 2
    locked = dictloop.LockedDict(mapping)
    assert len(locked) == 2 and locked.snapshot() == {"a": 1, "b": 2}
    assert locked.get("a") == 1


def test_locked_dict_get_default_none_value_and_missing_delete():
    locked = dictloop.LockedDict({"a": None, "b": 1})
    assert locked.get("a", "fallback") is None
    assert locked.get("missing", "fallback") == "fallback"
    assert locked.get("missing") is None
    locked.set("b", 5)
    locked.delete("a")
    assert len(locked) == 1 and locked.get("b") == 5
    with pytest.raises(KeyError):
        locked.delete("missing")


def test_locked_dict_snapshot_is_a_plain_shallow_dict():
    locked = dictloop.LockedDict({"a": [1], "b": 2})
    snap = locked.snapshot()
    assert type(snap) is dict and isinstance(locked.keys(), list)
    snap["c"] = 3
    snap["a"].append(9)
    assert locked.keys() == ["a", "b"]
    assert locked.get("a") == [1, 9] and locked.get("a") is snap["a"]


def test_locked_dict_from_ordereddict_and_defaultdict_returns_a_plain_dict():
    od = collections.OrderedDict([("x", 1), ("y", 2)])
    dd = collections.defaultdict(int, {"x": 1})
    locked_od = dictloop.LockedDict(od)
    locked_dd = dictloop.LockedDict(dd)
    assert type(locked_od.snapshot()) is dict and locked_od.snapshot() == {"x": 1, "y": 2}
    assert type(locked_dd.snapshot()) is dict and locked_dd.snapshot() == {"x": 1}


def test_locked_swap_removes_and_inserts_in_one_step():
    locked = dictloop.LockedDict({"a": 1, "b": 2})
    assert locked.swap("a", "c", 3) == 1
    assert locked.keys() == ["b", "c"]
    assert len(locked) == 2
    assert locked.get("a") is None and locked.get("c") == 3


def test_locked_swap_with_a_missing_key_raises_and_inserts_nothing():
    locked = dictloop.LockedDict({"a": 1})
    with pytest.raises(KeyError):
        locked.swap("missing", "new", 2)
    assert locked.keys() == ["a"]


def test_locked_swap_with_an_unhashable_new_key_removes_nothing():
    locked = dictloop.LockedDict({"a": 1, "b": 2})
    with pytest.raises(TypeError):
        locked.swap("a", ["c"], 3)
    assert locked.keys() == ["a", "b"] and locked.get("a") == 1


def test_locked_mutate_runs_a_batch_under_one_lock_hold_and_returns_its_result():
    locked = dictloop.LockedDict({"x": 1, "y": 2})

    def drop_x_add_z(data: dict) -> int:
        data.pop("x")
        data["z"] = 3
        return sum(data.values())

    assert locked.mutate(drop_x_add_z) == 5
    assert locked.keys() == ["y", "z"]


def test_locked_swap_never_exposes_the_mid_swap_size_to_a_snapshot_reader():
    locked = dictloop.LockedDict({f"k{i:05d}": i for i in range(1000)})
    queue = collections.deque(f"k{i:05d}" for i in range(1000))
    stop = threading.Event()
    errors: list[str] = []
    seen: list[int] = []

    def writer() -> None:
        try:
            for n in range(2000):
                old = queue.popleft()
                new = f"w{n:07d}"
                locked.swap(old, new, n)
                queue.append(new)
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    def reader() -> None:
        try:
            while not stop.is_set():
                seen.append(len(locked.snapshot()))
        except Exception as exc:                       # noqa: BLE001 - recorded
            errors.append(repr(exc))

    previous_interval = sys.getswitchinterval()
    sys.setswitchinterval(0.00001)
    try:
        reader_thread = threading.Thread(target=reader)
        writer_thread = threading.Thread(target=writer)
        reader_thread.start()
        writer_thread.start()
        writer_thread.join(timeout=30)
        stop.set()
        reader_thread.join(timeout=30)
    finally:
        sys.setswitchinterval(previous_interval)
    assert not errors
    assert seen and set(seen) == {1000}
    assert len(locked) == 1000
