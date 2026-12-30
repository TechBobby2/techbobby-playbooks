"""Iteration helpers for dicts that change while you loop. Standard library only."""
from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import TypeVar

K = TypeVar("K")
V = TypeVar("V")


def keys(d: Mapping[K, V]) -> list[K]:
    """Return the keys as a list taken before the loop starts."""
    return list(d)


def items(d: Mapping[K, V]) -> list[tuple[K, V]]:
    """Return (key, value) pairs as a list taken before the loop starts."""
    return list(d.items())


def drop_where(d: dict[K, V], predicate: Callable[[K, V], bool]) -> list[K]:
    """Delete every key whose (key, value) satisfies predicate.

    The keys are collected before the first delete, so d is never mutated while it is
    iterated. The predicate must not modify d; if it raises, nothing has been deleted.
    Returns the removed keys in iteration order.
    """
    doomed = [key for key, value in d.items() if predicate(key, value)]
    for key in doomed:
        del d[key]
    return doomed


def rewrite_where(d: dict[K, V], predicate: Callable[[K, V], bool],
                  make: Callable[[K, V], V]) -> int:
    """Replace values in place and return how many values changed.

    The key set never changes: assigning to a key that is already present does not move the
    size, so the loop walks a snapshot of the keys in list(d). A key whose new value
    compares equal to the old one is still assigned but is not counted as changed.
    """
    changed = 0
    for key in list(d):
        value = d[key]
        if predicate(key, value):
            new = make(key, value)
            if new != value:
                changed += 1
            d[key] = new
    return changed


def pop_all(d: dict[K, V]) -> list[tuple[K, V]]:
    """Drain a dict from the end: while d: d.popitem(), no iterator involved.

    The order is whatever popitem() gives: LIFO for dict and OrderedDict, first item for
    UserDict, whose popitem() comes from MutableMapping.
    """
    out: list[tuple[K, V]] = []
    while d:
        out.append(d.popitem())
    return out


class LockedDict:
    """A dict whose reads and writes share one lock; iteration runs on a copy made under it."""

    def __init__(self, mapping: Mapping[K, V] | None = None) -> None:
        self._lock = threading.Lock()
        self._data: dict[K, V] = dict(mapping) if mapping is not None else {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def get(self, key: K, default: V | None = None) -> V | None:
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: K, value: V) -> None:
        with self._lock:
            self._data[key] = value

    def delete(self, key: K) -> None:
        with self._lock:
            del self._data[key]

    def swap(self, old_key: K, new_key: K, value: V) -> V:
        """Delete old_key and insert new_key -> value while holding the lock once.

        A snapshot() sees the dict before both changes or after both, never in between.
        If new_key is not already present, the size goes from n to n, not n to n-1 to n;
        if new_key is already in the dict, the insert overwrites its value and the size
        drops by one. Raises TypeError if new_key is unhashable and KeyError if old_key
        is missing; either way nothing is removed and nothing is inserted. Returns the
        value removed.
        """
        with self._lock:
            hash(new_key)
            old = self._data.pop(old_key)
            self._data[new_key] = value
            return old

    def mutate(self, fn: Callable[[dict[K, V]], object]) -> object:
        """Run fn(data) with the lock held and return its result.

        Use it for a batch of changes that snapshot() must see as one step. fn receives
        the wrapped dict itself and must not call back into this LockedDict (the lock is
        not re-entrant).
        """
        with self._lock:
            return fn(self._data)

    def snapshot(self) -> dict[K, V]:
        """Return a shallow dict copy taken while the lock is held; iterate it outside it."""
        with self._lock:
            return self._data.copy()

    def keys(self) -> list[K]:
        with self._lock:
            return list(self._data)
