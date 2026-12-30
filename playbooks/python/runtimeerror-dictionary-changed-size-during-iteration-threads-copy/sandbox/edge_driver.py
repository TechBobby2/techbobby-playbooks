"""Run one dictloop.py edge case and print its result as JSON."""
from __future__ import annotations

import collections
import json
import pathlib
import sys
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dictloop  # noqa: E402


class FalsyMap(dict):
    """A non-empty mapping whose truth value is False (a Mapping may define __bool__)."""

    def __bool__(self) -> bool:
        return False


def err(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def case_empty_container() -> dict:
    d: dict = {}
    return {
        "keys": dictloop.keys(d),
        "items": dictloop.items(d),
        "drop": dictloop.drop_where(d, lambda k, v: True),
        "rewrite": dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v),
        "pop": dictloop.pop_all(d),
        "after": d,
    }


def case_empty_locked() -> dict:
    locked = dictloop.LockedDict()
    return {
        "len": len(locked),
        "bool": bool(locked),
        "keys": locked.keys(),
        "snapshot": locked.snapshot(),
        "get_missing": locked.get("missing"),
        "get_default": locked.get("missing", "fallback"),
    }


def case_nested_snapshot() -> dict:
    d = {"a": {"x": 1}, "b": {"y": 2}}
    key_list = dictloop.keys(d)
    pair_list = dictloop.items(d)
    d["a"]["x"] = 99
    d["c"] = {"z": 3}
    return {
        "key_list": key_list,
        "pair_list": pair_list,
        "snapshot_len": len(pair_list),
        "shallow_shared": pair_list[0][1] is d["a"],
        "new_key_in_snapshot": any(key == "c" for key, _ in pair_list),
    }


def case_defaultdict_read() -> dict:
    dd = collections.defaultdict(list, {"a": [1], "b": [2]})
    keys = dictloop.keys(dd)
    pairs = dictloop.items(dd)
    return {
        "keys": keys,
        "pairs": pairs,
        "len_after_reads": len(dd),
        "factory_is_list": dd.default_factory is list,
        "missing_not_inserted": "missing" not in dd,
    }


def case_defaultdict_mutate() -> dict:
    dd = collections.defaultdict(int, {"x": 1, "y": 2, "z": 3})
    removed = dictloop.drop_where(dd, lambda k, v: v == 1)
    changed = dictloop.rewrite_where(dd, lambda k, v: v > 2, lambda k, v: v * 10)
    return {
        "removed": removed,
        "changed": changed,
        "items": list(dd.items()),
        "factory_is_int": dd.default_factory is int,
    }


def case_ordereddict_order() -> dict:
    od = collections.OrderedDict([("b", 2), ("a", 1), ("c", 3)])
    keys = dictloop.keys(od)
    removed = dictloop.drop_where(od, lambda k, v: v == 2)
    changed = dictloop.rewrite_where(od, lambda k, v: True, lambda k, v: v + 10 if v < 2 else v)
    after_rewrite = list(od.items())
    drained = dictloop.pop_all(od)
    return {
        "keys": keys,
        "removed": removed,
        "changed": changed,
        "after_rewrite": after_rewrite,
        "drained": drained,
        "left": list(od.items()),
    }


def case_userdict_order() -> dict:
    ud = collections.UserDict({"a": 1, "b": 2, "c": 3})
    keys = dictloop.keys(ud)
    items = dictloop.items(ud)
    removed = dictloop.drop_where(ud, lambda k, v: v == 1)
    changed = dictloop.rewrite_where(ud, lambda k, v: v > 2, lambda k, v: v * 10)
    after_rewrite = list(ud.items())
    drained = dictloop.pop_all(ud)
    return {
        "keys": keys,
        "items": items,
        "removed": removed,
        "changed": changed,
        "after_rewrite": after_rewrite,
        "drained": drained,
        "left": list(ud.items()),
    }


def case_mapping_proxy() -> dict:
    mp = types.MappingProxyType({"a": 1, "b": 2})
    out = {"keys": dictloop.keys(mp), "items": dictloop.items(mp)}
    try:
        dictloop.drop_where(mp, lambda k, v: True)
        out["drop_error"] = "none"
    except Exception as exc:                           # noqa: BLE001 - recorded
        out["drop_error"] = err(exc)
    try:
        dictloop.rewrite_where(mp, lambda k, v: True, lambda k, v: v + 1)
        out["rewrite_error"] = "none"
    except Exception as exc:                           # noqa: BLE001 - recorded
        out["rewrite_error"] = err(exc)
    return out


def case_predicate_raises() -> dict:
    d = {"a": 1, "b": 2, "c": 3}

    def predicate(key: str, value: int) -> bool:
        if key == "b":
            raise ValueError("boom")
        return True

    try:
        dictloop.drop_where(d, predicate)
        error = "none"
    except Exception as exc:                           # noqa: BLE001 - recorded
        error = err(exc)
    return {"error": error, "after": d}


def case_rewrite_identity() -> dict:
    d = {"a": 1, "b": 2}
    before = dict(d)
    changed = dictloop.rewrite_where(d, lambda k, v: True, lambda k, v: v)
    return {"changed": changed, "same_values": d == before, "after": d}


def case_rewrite_mixed() -> dict:
    d = {"a": 1, "b": 2, "c": 3}
    changed = dictloop.rewrite_where(d, lambda k, v: True,
                                     lambda k, v: v + 1 if k == "a" else v)
    return {"changed": changed, "after": d}


def case_rewrite_adds_key() -> dict:
    d = {"a": 1, "b": 2}

    def make(key: str, value: int) -> int:
        d[f"new_{key}"] = value
        return value + 1

    try:
        changed = dictloop.rewrite_where(d, lambda k, v: True, make)
        error = "none"
    except Exception as exc:                           # noqa: BLE001 - recorded
        changed, error = -1, err(exc)
    return {"changed": changed, "error": error, "keys": sorted(d), "after": d}


def case_locked_falsy_mapping() -> dict:
    mapping = FalsyMap({"a": 1, "b": 2})
    locked = dictloop.LockedDict(mapping)
    return {
        "mapping_truthy": bool(mapping),
        "mapping_len": len(mapping),
        "len": len(locked),
        "snapshot": locked.snapshot(),
        "get_a": locked.get("a"),
    }


def case_locked_defaults() -> dict:
    locked = dictloop.LockedDict({"a": None, "b": 1})
    none_value = locked.get("a", "fallback")
    locked.set("b", 5)
    locked.delete("a")
    try:
        locked.delete("missing")
        missing_error = "none"
    except Exception as exc:                           # noqa: BLE001 - recorded
        missing_error = err(exc)
    return {
        "get_none_value": none_value,
        "get_missing_default": locked.get("missing", "fallback"),
        "get_missing_none": locked.get("missing"),
        "len_after_set_delete": len(locked),
        "b": locked.get("b"),
        "missing_delete": missing_error,
    }


def case_locked_snapshot_shape() -> dict:
    locked = dictloop.LockedDict({"a": [1], "b": 2})
    snap = locked.snapshot()
    snap["c"] = 3
    snap["a"].append(9)
    return {
        "snapshot_type": type(snap).__name__,
        "snapshot_keys": sorted(snap),
        "store_keys": locked.keys(),
        "store_type": type(locked.keys()).__name__,
        "nested_shared": locked.get("a"),
        "nested_is_shared": locked.get("a") is snap["a"],
    }


def case_locked_from_collections() -> dict:
    od = collections.OrderedDict([("x", 1), ("y", 2)])
    dd = collections.defaultdict(int, {"x": 1})
    locked_od = dictloop.LockedDict(od)
    locked_dd = dictloop.LockedDict(dd)
    return {
        "od_snapshot": locked_od.snapshot(),
        "od_type": type(locked_od.snapshot()).__name__,
        "dd_snapshot": locked_dd.snapshot(),
        "dd_type": type(locked_dd.snapshot()).__name__,
    }


def case_keys_items_fresh_lists() -> dict:
    d = {"a": 1, "b": 2}
    keys = dictloop.keys(d)
    pairs = dictloop.items(d)
    keys.append("c")
    pairs.append(("c", 3))
    return {
        "keys_type": type(keys).__name__,
        "pairs_type": type(pairs).__name__,
        "pair_types": sorted({type(pair).__name__ for pair in pairs}),
        "dict_keys_after": list(d),
        "returned_keys": keys,
    }


CASES = {
    "empty_container": case_empty_container,
    "empty_locked": case_empty_locked,
    "nested_snapshot": case_nested_snapshot,
    "defaultdict_read": case_defaultdict_read,
    "defaultdict_mutate": case_defaultdict_mutate,
    "ordereddict_order": case_ordereddict_order,
    "userdict_order": case_userdict_order,
    "mapping_proxy": case_mapping_proxy,
    "predicate_raises": case_predicate_raises,
    "rewrite_identity": case_rewrite_identity,
    "rewrite_mixed": case_rewrite_mixed,
    "rewrite_adds_key": case_rewrite_adds_key,
    "locked_falsy_mapping": case_locked_falsy_mapping,
    "locked_defaults": case_locked_defaults,
    "locked_snapshot_shape": case_locked_snapshot_shape,
    "locked_from_collections": case_locked_from_collections,
    "keys_items_fresh_lists": case_keys_items_fresh_lists,
}


def main() -> None:
    name = sys.argv[1]
    if name not in CASES:
        raise SystemExit(f"unknown edge case: {name}")
    print(json.dumps(CASES[name](), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
