# RuntimeError: dictionary changed size during iteration — and when it stays silent

Six containers x five mutations, each cell run in five fresh child interpreters (150 runs)
on Linux 6.12.123-guest-1.2 with CPython 3.12.16: 19 cells raised RuntimeError (6 the title
message, 2 `dictionary keys changed during iteration`, 4 `OrderedDict mutated during
iteration`, 3 `Set changed size during iteration`, 4 `deque mutated during iteration`),
10 returned without an error and one is not applicable (a set has no values). A five-item
set that removes one element and adds one on every visit ran 10 times and stayed at 5
items; a list that removed the current item visited 3 of 5 and kept `[1, 3]`. Against one
writer thread (pop one key, insert one key) at a 0.00001 s switch interval, a `for` loop
failed 12,804 times in 25,605 calls and `json.dumps(d, indent=1)` failed 3,875 times in
4,492 on CPython 3.12, where `indent` leaves the C encoder; `list(d)`, `d.copy()`,
`sorted(d)` and `json.dumps(d)` raised 0 times, and their 1,999-key results were the dict's
exact size mid-swap, not partial copies. `json.dumps(d, default=fn)` raised nothing yet
wrote 1,810 to 2,461 keys. `sandbox/dictloop.py` takes the snapshot before the loop and
wraps the lock, and 69 pytest checks hold the records.

Article: <https://techbobby.com/runtimeerror-dictionary-changed-size-during-iteration-threads-copy/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    69 passed

CPython 3.12 with pytest 8.3.4, standard library only; nothing needs the network. The 69
checks are 60 replay checks and 9 live tests. Replay reads the 12 JSON records under
`results/`, verifies the 24 quotations in `sources/` (12 documentation passages and 12
CPython 3.12.16 source line ranges), and runs the dictloop.py module checks. Live
(`tests/test_live.py`) re-runs the recorded rules: the title message on add and delete,
`dictionary keys changed during iteration` after a same-size delete-plus-add at visit 5,
a five-item set swap running 10 times under PYTHONHASHSEED=0, the OrderedDict, deque and
set messages, a list delete visiting 3 of 5, the quick-fix snippets from exit 1 to exit 0,
six recorded cells through `sandbox/mutate_driver.py` in fresh child interpreters,
dictloop.py's snapshot helpers, and `LockedDict.swap()` overwriting an existing new_key.
The probes under `probes/` are the harness that produced the records and are not run in CI.

## Expected output

    $ python3 sandbox/snippet_before.py
    RuntimeError: dictionary changed size during iteration
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    sessions left: ['a1', 'c3']
    $ echo $?
    0

The Quick fix is one line: `for session, seen in sessions.items():` becomes
`for session, seen in list(sessions.items()):` (line 15 of the 19-line script). With no
stale session, `sandbox/snippet_before_clean.py` exits 0 and prints
`sessions left: ['a1', 'b2', 'c3', 'd4']`: the error depends on the data, not on the line.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_mutate.json`) | 6 containers x 5 mutations x 5 child interpreters = 150 | 19 RuntimeError, 10 returned, 1 n/a; 30 of 30 cells identical in all 5 runs; value change returned on all 5 containers that have values |
| Seed spread (`results/02_mutate_unpinned.json`) | set swap x 5 runs with no PYTHONHASHSEED | 7 to 11 visits, 5 of 5 returned with no error |
| Experiment B (`results/03_threads.json`) | 6 reader methods x 2 intervals x 5 reps x 0.4 s = 60; 2,000 string keys | 0.005 s: for 137 failures in 29,636 calls, indent=1 89 in 1,372; 0.00001 s: for 12,804 in 25,605 (9,928 keys changed, 2,876 size changed), indent=1 3,875 in 4,492; list, copy, sorted, json 0 failures (6,381 calls); 1,999 keys returned: list(d) 15,987 of 112,573, d.copy() 9,240 of 56,488, sorted(d) 8,121 of 62,827 |
| default callback (`results/03_default.json`) | json.dumps(d, default=fn) x 2 intervals x 5 = 10 | 0 failures in 3,090 calls at 0.00001 s (0 in 2,499 at 0.005 s); 1,810 to 2,461 keys; 0 of 5,589 outputs invalid JSON |
| Cost (`results/04_cost.json`) | 6 walks x 3 sizes x 5 timed reps after one warm-up | 1,000,000 keys: for k, v in d.items() 24.258 ms, list(d.items()) 100.680 ms, d.copy().items() 36.100 ms, lock plus copy plus walk 35.787 ms, list(d) plus d[k] 250.575 ms (max 267.491 ms) |
| Quick fix (`results/05_quickfix.json`) | 5 layouts x 5 = 25 | before exit 1 (5 of 5 identical), after exit 0 prints `sessions left: ['a1', 'c3']` (5 of 5) |
| LockedDict stress (`results/09_locked.json`) | delete()+set(), swap(), mutate(fn) x 2 intervals x 5 runs x 0.4 s = 30 | split saw 1,999 keys in 34,181 of 57,614 snapshots at 0.005 s and 34,142 of 59,516 at 0.00001 s; swap 0 of 56,947 and mutate 0 of 57,066; every atomic snapshot held 2,000 keys |
| Cursor probe (`results/10_cursor.json`) | for-loop cursor read through ctypes x 2 intervals x 5 runs = 10 | 15 returns of 10 keys or fewer had di_pos above dk_nentries (3,246 to 3,434 against 2,000 to 2,149), smallest 1 key; cursor ran as far as 5,461 |
| Module (`results/06_module.json`) | 26 dictloop.py checks x 5 runs, plus a two-writer snapshot stress run | 26 of 26 checks as expected; 431,008 to 490,886 snapshot calls per run, sizes rose from 0 to 2,000 |
| Edge cases (`results/08_edges.json`) | 17 dictloop.py cases x 5 fresh interpreters = 85 | 17 of 17 as expected |
| Sources (`results/05_sources.json`) | 12 documentation passages, 12 source line ranges | 24 of 24 quotations verified |

## Read an error you already have

`sandbox/dictloop.py` is one standard-library module.

- `keys(d)` and `items(d)` return a list snapshot taken before the loop starts, so a delete
  or an insert inside the loop cannot move an iterator. `drop_where(d, predicate)` collects
  the matching keys on a read-only pass and deletes them in a second loop, returning the
  removed keys; a predicate that raises leaves the dict untouched. `rewrite_where(d,
  predicate, make)` assigns to existing keys only (the key set never moves) and returns how
  many values changed. `pop_all(d)` drains with `while d: d.popitem()` and returns the
  pairs in `popitem()` order (LIFO for dict and OrderedDict).
- `LockedDict` holds one `threading.Lock` around `get`, `set`, `delete`, `__len__`, `keys`
  and `snapshot()`; `snapshot()` returns a plain shallow dict copy taken under the lock so
  the caller iterates outside it. `swap(old_key, new_key, value)` deletes `old_key` and
  inserts `new_key -> value` under a single lock hold. If `new_key` is not already present
  the size stays the same and a snapshot never sees 1,999 keys; if `new_key` is already in
  the dict, the insert overwrites it and the size drops by one. A missing `old_key` raises
  KeyError and an unhashable `new_key` raises TypeError before anything is removed; either
  way nothing is inserted. `mutate(fn)` runs a callback on the wrapped dict under the lock
  and returns its result for a longer batch.
- `sandbox/recipes.py` has the two-pass `purge_stale()` and `merge_missing()`.
  `sandbox/snippet_before.py` and `snippet_after.py` are the Quick fix;
  `sandbox/mutate_driver.py` is the Experiment A cell runner.

## What it cannot tell you

- One Linux host, one CPython (3.12.16), one GIL, 4 CPUs. Python 3.13, 3.14, the
  free-threaded build, Windows, macOS and PyPy were not run; no 3.13 interpreter is
  installed on the host that recorded the numbers. The 3.13 `indent` branch is read from
  `Lib/json/encoder.py`, not measured.
- The thread numbers are one writer pattern (pop one key, insert one key), 2,000 string
  keys and a 0.4 s window; five repetitions are five repetitions, not a guarantee.
- Zero failures for `list(d)`, `d.copy()`, `sorted(d)` and `json.dumps(d)` is not a
  thread-safety claim: they returned exact snapshots of an instant that can be the writer's
  mid-swap 1,999-key state, and a loop that raises nothing can stop after one key.
- Experiment C ran with no other thread active, so its lock rows measure the lock's own
  cost only. Set iteration order depends on the hash seed: the 150 Experiment A runs
  pinned `PYTHONHASHSEED=0`.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
