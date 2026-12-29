# ImportError: cannot import name — partial module, cycle, or shadow

One pair of files prints three different error lines for the same circular import, a local
`random.py` adds a fourth that is not a cycle, and a local `email.py` prints a
`ModuleNotFoundError` ending `'email' is not a package`. 26 module layouts, five runs each
(130 child interpreters), on Linux 6.12.123-guest-1.2 with CPython 3.12.16 record the last
line, the exception attributes, what stays in `sys.modules`, and which of six fixes run.
`sandbox/importcycle.py` reads one error line, classifies it, and finds a top-level import
cycle in a folder. 102 pytest checks hold the records.

Article: <https://techbobby.com/importerror-cannot-import-name-partial-module-cycle-or-shadow/?v=5>

## Short answer

- **The same pair of files prints three different lines, and `import a` and `import b` name
  different modules.** `a.py` is `from b import B` and `b.py` is `from a import A`:
  `import a` gave `ImportError: cannot import name 'A' from partially initialized module 'a'
  (most likely due to a circular import) (/path/a.py)` and `import b` gave the same shape for
  `'B'` from `'b'`. Binding the module (`import a` then reading `a.A` mid-cycle) raises
  `AttributeError: partially initialized module 'a' has no attribute 'A'` instead. The name
  in the message is the module loaded first inside the cycle; a module imported before the
  cycle (`main.py` -> `x.py` -> `a.py` -> `b.py`) is not named.
- **Of 26 layouts, 16 failed: 11 ImportError, 2 AttributeError, 3 ModuleNotFoundError.** Nine
  lines carried the `partially initialized module` wording and the circular-import hint; 7
  lookalikes carried no hint. A plain `import` cycle runs (`plain_import_cycle` exited 0
  printing `A B`), a star import without `__all__` runs while silently skipping the name
  that did not exist yet, and a relative `from . import a` back edge runs.
- **A file named after a standard library module is not a cycle.** A local `random.py` gives
  `ImportError: cannot import name 'SystemRandom' from 'random' (/path/random.py)` with no
  hint; `typing.py` and `json.py` give the same no-hint shape. A local `email.py` and
  `from email.parser import Parser` give `ModuleNotFoundError: No module named
  'email.parser'; 'email' is not a package` with `err.name == 'email.parser'` and
  `err.path is None`; the top-level name `email` is in `sys.stdlib_module_names`.
- **Two tests pick out a path-carrying shadow: `err.name in sys.stdlib_module_names` and
  whether `err.path` sits inside your project folder.** Only `shadow_random` answered yes to
  both (1 of 7 scenarios); `from random import Nope` names `random` at a path outside the
  folder. `find_spec(err.name).origin` equalled `err.path` in all 4 layouts with a path, so
  that comparison separates nothing. For a `ModuleNotFoundError` ending `is not a package`,
  `err.path` is None: test `err.name.partition('.')[0] in sys.stdlib_module_names` instead
  (`email.parser` -> `email`, true). Both tests read the standard library set only, so a
  local `requests.py` shadowing an installed third-party package is not caught.
- **Moving the import inside the function exits 0 under `import a`, `python a.py` and
  `import b`; moving it below the definition passes only when `a.py` runs first.** Six
  changes to the failing pair each reached exit 0, five runs each identical: deferred
  import, below-definition import (only `import a`), `TYPE_CHECKING`, a third module, a
  module `__getattr__` in a package (`pkg/__init__.py` + `pkg/sub.py`), and
  `try/except ImportError`. The deferred fix removes `B` from what `a.py` exports: an
  outside `from a import B` then exits 1 with `ImportError: cannot import name 'B' from 'a'`.
- **While the cycle is failing the module object is already in `sys.modules` with
  `_initializing` true; after the failure both modules have left it.** `'a' in sys.modules`
  was False after the ImportError was caught and a second `import a` raised the same
  message. Catching the error and retrying cannot help.
- **A static top-level graph is a candidate finder, not a verdict.** It drew a cycle in 15
  of the 26 layouts and only 8 of those failed at runtime; 7 layouts with a cycle ran
  cleanly (`plain_import_cycle`, `relative_import_ok`, `star_cycle`, `main_reexec`,
  `try_swallow`, `bottom_fix`, `getattr_fix`). Eight failures had no graph cycle: four
  shadows, three missing names or modules, and `importlib.import_module`.

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    102 passed

CPython 3.12 with pytest 8.3.4 (`requirements.txt`); nothing needs the network. The 102
checks are 95 replay tests and 7 live tests. Replay reads the 13 JSON records under
`results/`, verifies the 29 quotations in `sources/` (15 documentation passages and 14
CPython 3.12.16 source line ranges), runs `importcycle.py` and its CLI in child
interpreters, and runs the two quick-fix scripts. Live (`tests/test_live.py`) writes a few of
the recorded layouts to fresh temporary folders and re-runs them with the runner's CPython
3.12: the from-cycle pair names the module loaded first, the plain cycle prints `A B`,
`attr_cycle` raises the partial-module AttributeError, the `random.py` shadow has no hint,
the `email.py` shadow gives `email.parser` with no path and top-level `email` in the stdlib
set, the deferred fix prints `A->B`, `bottom_fix` passes under `import a` and fails as
`python a.py`, and the `TYPE_CHECKING` and `__getattr__` fixes print `A` and `2 1`. The
probes under `probes/` are the harness that produced the records and are not run in CI.

## Read an import error you already have

`sandbox/importcycle.py` is one file that uses only the standard library and never imports
the code it scans.

- `parse_error(text)` reads the last non-empty line and returns `kind`, `exc`, `name`,
  `module`, `partial` and `path`. It raises `ValueError("not an import error line")` for
  anything else and `ValueError("ambiguous: multiple import error shapes matched")` if one
  line matches two shapes. A non-error line classifies as `unknown`.
- `classify(text)` returns one of the 4 kinds: `circular-import`, `missing-name`,
  `missing-module`, `missing-attribute` (or `unknown`).
- `top_level_imports(source, module, is_package)` walks module-level statements with `ast`:
  imports in ordinary `if`/`try`/`with` blocks, a class body and the `else:` branch of
  `if TYPE_CHECKING:` are counted; functions, the `if TYPE_CHECKING:` body and
  `if __name__ == '__main__':` are skipped.
- `build_graph(files)` maps local modules only, adds a submodule candidate for
  `from pkg import sub` when `pkg.sub` exists, and adds every local parent package for a
  dotted import. `find_cycle(graph)` does a sorted DFS and returns a closed path such as
  `["a", "b", "a"]`, or `[]`.
- `explain(text, graph=None)` adds the cycle and one action sentence for the kind; the four
  actions match the four kinds.

    $ python3 sandbox/importcycle.py
    circular-import	a	A
    circular-import	a	A
    missing-name	random	SystemRandom
    missing-module	nope	-

    $ python3 sandbox/importcycle.py --text "ImportError: cannot import name 'A' from partially initialized module 'a' (most likely due to a circular import) (/app/a.py)" --json
    {"action": "move the import inside the function that calls it, or below the definition it needs, or move the shared name to a third module both sides import", "cycle": [], "exc": "ImportError", "kind": "circular-import", "module": "a", "name": "A", "partial": true, "path": "/app/a.py"}

    $ python3 sandbox/importcycle.py --graph demo/cycle
    cycle: a -> b -> a

    $ python3 sandbox/importcycle.py --graph demo/plain
    cycle: a -> b -> a

`--graph demo/plain` prints a cycle because the static graph sees the edges even though
`plain_import_cycle` ran cleanly; that is the point of the graph-total table. `--text` with
`--json` prints one dictionary, `--graph DIR` prints `cycle: ...` or `no cycle`, and an
unknown text or a missing directory exits 2.

## Quick fix

In `a.py`, move `from b import B` inside the function that calls it. The pair of files the
scripts write to a fresh folder:

    # Before: a.py (exits 1 under import a, python a.py and import b)
    from b import B

    def A():
        return 'A'

    # After: a.py (exits 0 under import a, python a.py and import b)
    def A():
        return 'A'

    def get_b():
        from b import B
        return B()

`sandbox/snippet_before.py` and `snippet_after.py` are 28 lines each and differ only on
line 8 (`A_SOURCE`). Before exits 1 printing `ImportError: cannot import name 'A' from
partially initialized module 'a'`; after exits 0 printing `A B`; 5 of 5 runs each. `python
a.py` also prints three lines (`a __main__`, `b b`, `a a`) because the file runs once as
`__main__` and again as module `a`. Moving the import below `def A` passes only when `a.py`
imports first.

## What it measured

Host: Linux `6.12.123-guest-1.2`, x86-64, 4 CPUs, glibc 2.41, CPython 3.12.16.

- **Cases** (`results/02_cases.json`): 26 layouts x 5 runs = 130 child interpreters, 26 of 26
  identical in all 5 runs. 16 failed, 10 ran clean. The four shadow layouts: `random.py`,
  `typing.py`, `json.py` (missing-name ImportError) and `email.py` (missing-module
  ModuleNotFoundError, `'email' is not a package`).
- **State** (`results/03_state.json`): while the failing `from b import B` runs inside `a`,
  `a.__spec__._initializing` is True and `vars(a)` has no public names; after the failure
  neither `a` nor `b` is in `sys.modules`; a second `import a` raises the same message.
- **Quick fix** (`results/04_quickfix.json`, `04_snippets.json`): five shell checks, 5 runs
  each identical; Before/After 28 lines, line 8 the only difference.
- **Entry orders** (`results/09_entry.json`): 7 layouts x 3 entry orders (`import a`,
  `python a.py`, `import b`) x 5 runs = 105 child interpreters, all 21 rows identical. Before
  fails under all three; the deferred import exits 0 under all three; moving the import
  below the definition exits 0 only under `import a` (including the subclass and decorator
  variants).
- **Exception attributes** (`results/10_attrs.json`): 7 scenarios x 5 runs: cycle,
  `shadow_random`, `shadow_email` (`from email.parser import Parser`), `missing_name`,
  `missing_name_stdlib`, `missing_module`, `attr_cycle`. Only `shadow_random` has both
  `err.name in sys.stdlib_module_names` and `err.path` inside the folder; `shadow_email`
  has `err.name` `email.parser`, `err.path` None, `not_a_package` true, `name_in_stdlib`
  false and `top_in_stdlib` true. All 7 identical 5/5.
- **Outside caller** (`results/12_external.json`): 2 layouts x 5 commands x 5 runs = 50;
  after the deferred fix `from a import B` exits 1 with `cannot import name 'B' from 'a'`.
- **First loaded** (`results/13_first_loaded.json`): `main.py -> x.py -> a.py -> b.py` and
  the `b` variant, 3 entries x 5 runs = 30; `x` is never named.
- **Threads** (`results/08_threads.json`): two threads call `importlib.import_module('a')`
  and `('b')` behind a `threading.Barrier(2)`, 5 runs: both raises ImportError in 5/5, with
  exactly one hinted line each run (on `a` in 5, on `b` in 0).
- **Graph** (`results/07_graph.json`): 15 layouts carry a graph cycle (8 failed, 7 clean);
  8 failed without one (four shadows, three missing names or modules, `importlib_cycle`);
  3 clean without one. Seven synthetic folders checked the skip rules.
- **Module** (`results/06_module.json`): `parse_error()`, `classify()`, `top_level_imports()`,
  `build_graph()`, `find_cycle()`, `explain()` on 10 inputs, the CLI and edge inputs.
- **Sources** (`results/05_sources.json`): 29 verified quotations (15 documentation
  passages, 14 CPython 3.12.16 source line ranges); `sources/docs/` holds the saved HTML
  pages, `sources/src/` the CPython files.

## What it cannot tell you

- One host, one interpreter (CPython 3.12.16 on Linux). PyPy, Python 3.13+, a free-threaded
  build, Windows/macOS, `importlib.reload`, namespace packages, `zipimport`, C extensions,
  `.pth` files, case-insensitive file systems and traceback frames were not measured. On
  Python 3.13 and later a top-level cycle in the script's folder can print a
  `consider renaming` wording instead of the circular hint (reported on 3.13.5 in
  python/cpython#136094 and the 3.13 What's New, gh-95754; not measured).
- `sys.stdlib_module_names` is the 3.12.16 interpreter's set. Both shadow tests read that
  set only, so a local file named after an installed third-party package is outside them
  (not measured).
- Only the last stderr line is recorded; traceback frames above it are not compared. The
  graph reads top-level imports only and skips functions, the `TYPE_CHECKING` body and
  `__main__` guards, so `importlib.import_module` is invisible to it.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
