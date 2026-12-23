# ModuleNotFoundError: the script's folder is not the project root

`python app/main.py` puts `app/` at the front of sys.path, not the project root, so `import app`
raises ModuleNotFoundError while `python -m app.main` from the same directory imports the
package. 23 launch cells, seven runs each (161 runs), on Linux 6.12.123-guest-1.2 with glibc 2.41
and CPython 3.12.16 record the first sys.path entry each launch mode adds. 11 precedence cells
(five copies of one module), 13 bytecode cells, 12 timing measurements, 6 .pth import-line cells,
8 packaging cells, 10 uncaught-exit cells and 8 lookup-detail measurements sit beside them.
`sandbox/pathdoctor.py` reads sys.path without importing anything and returns a verdict. 33
pytest checks hold the records.

## Short answer

- **A script launch prepends the script's folder, after resolving symlinks.** In 7 of 7 runs
  `python app/main.py` had `app/ (script dir)` at sys.path[0] and `python -m app.main` from the
  root had the project root. 11 of 23 cells imported the package, 8 raised ModuleNotFoundError
  (6 caught by the fixture, 2 left uncaught) and 4 exited 1 before the first line.
- **Entry 0 is the script's folder, the cwd, or nothing.** `-m` prepends the working directory;
  `-c` and stdin prepend the empty string, which means the cwd; a venv console script has
  `venv/bin` at entry 0, with the root added later by a `.pth` file. `-P` and `PYTHONSAFEPATH=1`
  drop entry 0 (exit 1), `-I` also ignores PYTHONPATH and the cwd (`python312.zip` at entry 0,
  4 entries), and `-I` with a local `json.py` lets the standard library win again.
- **Precedence is fixed: entry 0 (script dir or cwd) > PYTHONPATH > stdlib > site-packages >
  .pth paths in sorted filename order.** A local `json.py` beside the script won over the stdlib
  in 7 of 7 runs, as did a `json.py` on PYTHONPATH; `a_first.pth` came before `b_second.pth`,
  site-packages beat both, and `-S` added no `.pth` path at all.
- **Timestamp bytecode is trusted when size and whole-second mtime match.** A same-size edit
  with the old mtime restored ran `v1` in 7 of 7 runs, and a same-second edit did too. Compiled
  checked-hash the same edit ran `v2` (7 of 7); unchecked-hash ran `v1`. Deleting `__init__.py`
  turns the folder into a namespace package (`ImportError: cannot import name 'VALUE' from 'app'
  (unknown location)`).
- **Timings: cold import 28.360 ms against 1.786 ms for a warm pyc, a factor of 15.9.** Startup
  medians are 6.257 to 6.877 ms across flags. 1,000 missing sys.path entries add 8.382 ms to the
  first import in a process (8.466 ms against 0.084 ms); after that lookup, importing a real
  module behind the same 1,000 entries takes 0.161 ms, while a name that does not exist costs
  10.502 ms.
- **A .pth import line runs at startup, before the first line of your code.** Lines starting
  with `import ` (or `import` then a tab) are exec()'d in `site.addpackage`'s frame; a failing
  one prints the error and skips the rest of that file, and the process still exits 0. `-S`
  skips both path and import lines.
- **A zipapp and a PEP 660 editable install import through mechanisms pathdoctor cannot see.**
  Running `app.pyz` puts the archive path at sys.path[0]; pip's editable install writes
  `__editable__.editdemo-0.1.0.pth`, whose import line installs `_EditableFinder`. `-S` skips
  it, and moving the `.pth` aside makes the import fail while the finder file is still there.

## What it measured

23 launch cells, 7 runs each, same fixture project. S = sys.path[0]:

| Cell | Launch | S | Result |
|---|---|---|---|
| `script_app_main` | `python app/main.py` from the project root | app/ | ModuleNotFoundError (caught) |
| `module_root` | `python -m app.main` from the project root | project root | imported |
| `module_other_cwd` | `python -m app.main` from another directory | none | exit 1 |
| `module_subdir_cwd` | `python -m app.main` from scripts/ | none | exit 1 |
| `script_in_scripts` | `python scripts/run.py` from the project root | scripts/ | ModuleNotFoundError (caught) |
| `script_pythonpath` | `python scripts/run.py`, PYTHONPATH = project root | scripts/ | imported |
| `module_pythonpath_other` | `python -m app.main` from elsewhere, PYTHONPATH set | other/ cwd | imported |
| `safe_path_m` | `python -P -m app.main` | none | exit 1 |
| `safe_path_env` | `PYTHONSAFEPATH=1 python -m app.main` | none | exit 1 |
| `safe_path_with_pythonpath` | `python -P -m app.main`, PYTHONPATH set | project root | imported |
| `isolated_i` | `python -I -c 'import app'`, PYTHONPATH and cwd set | python312.zip | ModuleNotFoundError (caught) |
| `dash_c_root` | `python -c 'import app'` from the root | cwd `''` | imported |
| `dash_c_other` | `python -c 'import app'` from another directory | cwd `''` | ModuleNotFoundError (caught) |
| `stdin_script` | `python (stdin) < scripts/run.py` from the root | cwd `''` | imported |
| `symlink_script` | `python bin/link.py`, a symlink to scripts/run.py | scripts/ | ModuleNotFoundError (caught) |
| `cron_like` | cwd=$HOME, no PYTHONPATH, absolute script path | scripts/ | ModuleNotFoundError (caught) |
| `venv_pth_script` | venv python runs the script, `proj.pth` adds the root | scripts/ | imported |
| `venv_console_script` | console script in venv/bin, `proj.pth` present | venv/bin | imported |
| `quickfix_script` | scripts/run_fixed.py with the six-line quick fix on top | project root | imported |
| `no_site_m` | `python -S -m app.main` | project root | imported |
| `src_pth_c` | venv python -c 'import srclib', `srclib.pth` points at src/ | cwd `''` | imported |
| `uncaught_app_main` | `python app/main_uncaught.py`, no try/except | app/ | ModuleNotFoundError (uncaught) |
| `uncaught_in_scripts` | `python scripts/run_uncaught.py`, no try/except | scripts/ | ModuleNotFoundError (uncaught) |

11 precedence cells x 7 runs, five copies of `conf.py` (and `json.py` for the stdlib rows):

| Cell | Winner |
|---|---|
| `script_dir_beats_all` | scripts dir |
| `pythonpath_beats_site` | PYTHONPATH |
| `cwd_beats_site` | cwd |
| `cwd_beats_pythonpath` | cwd |
| `isolated_uses_site` | site-packages |
| `site_beats_pth` | site-packages |
| `pth_alphabetical_first` | pth first |
| `pth_skipped_with_S` | ModuleNotFoundError: No module named 'conf' |
| `stdlib_shadow_script_dir` | scripts dir json |
| `stdlib_shadow_pythonpath` | PYTHONPATH json |
| `stdlib_wins_isolated` | stdlib |

13 bytecode cells x 7 runs (`results/05_pycache.json`): cold tree `v1` (writes the cache), warm
match `v1` (not rewritten), same-size edit two seconds later `v2`, same-second edit `v1`,
same-size edit with the old mtime restored `v1`, longer edit with the old mtime `version-2`,
checked-hash before the old-mtime edit `v2`, unchecked-hash `v1`, read-only `__pycache__` `v1`,
`PYTHONDONTWRITEBYTECODE=1` `v1` with no cache written, `init_removed_namespace` exit 1,
`source_deleted_pyc_only` exit 1, `legacy_pyc_beside_source` `v1`.

Timing, 7 runs each, medians (`results/06_timing.json`):

| Measurement | Median ms |
|---|---:|
| startup, plain | 6.877 |
| startup, `-S` | 5.496 |
| startup, `-I` | 6.322 |
| startup, venv | 6.257 |
| import, cold source | 28.360 |
| import, warm pyc | 1.786 |
| import, stale timestamp pyc recompiled | 2.036 |
| import, checked-hash | 1.899 |
| import, unchecked-hash | 1.697 |
| import, 0 missing entries | 0.084 |
| import, 100 missing entries | 1.095 |
| import, 1,000 missing entries | 8.466 |

Lookup detail, 7 runs each (`results/13_lookup_extra.json`): a failed lookup behind 1,000
entries 10.502 ms, the real module right after it 0.161 ms, 100 fresh missing entries 1.151 ms,
1,000 fresh missing entries 10.727 ms, a second module 0.159 ms, and a repeat import from
`sys.modules` 0.001 ms. All 1,000 missing entries were cached as `None` in
`sys.path_importer_cache` (total 1,009 entries).

## Run it

    python3 -m pytest tests -q

    33 passed in 0.34s

The 33 checks are 29 replay tests (the module, every recorded cell, the timing, precedence,
lookup, packaging and uncaught records, the 25 quotations and the quick-fix module) and 4 live
cells that start child interpreters on a fresh fixture project. `requirements.txt` pins pytest
8.3.4 only. `probes/12_packaging.py` reruns `pip install -e`, which fetches setuptools over the
network; the records and tests do not.

    python3 probes/01_host.py         # interpreter, paths, flags
    python3 probes/02_launch.py       # all 23 launch cells x 7 runs
    python3 probes/03_precedence.py   # 11 precedence cells x 7 runs
    python3 probes/04_pth_import.py   # 6 .pth import-line cells x 7 runs
    python3 probes/05_pycache.py      # 13 bytecode cells x 7 runs
    python3 probes/06_timing.py       # 12 timings, 7 runs each
    python3 probes/07_sources.py      # verify the 25 quotations (18 docs + 7 stdlib lines)
    WP_APP_PASSWORD='<application password>' python3 probes/08_preexisting.py  # overlap check against published posts
    python3 probes/09_example.py      # record pathdoctor output on the failing script
    python3 probes/11_uncaught.py     # 10 uncaught-exit cells x 7 runs
    python3 probes/12_packaging.py    # 8 zipapp/editable cells x 7 runs
    python3 probes/13_lookup_extra.py # 8 lookup-detail measurements x 7 runs

## Diagnose it

`sandbox/pathdoctor.py` is standard-library only. `entry_kind(entry, cwd, stdlib)` names a
sys.path entry (cwd empty string, stdlib zip, stdlib, lib-dynload, site-packages, cwd, other).
`read_pth(path)` splits a .pth file into path lines and import lines. `module_file`,
`locate_above` and `scan` do the filesystem lookups, and `diagnose(module, sys_path, script,
cwd)` returns a `Report` with one of five verdicts: `importable`, `shadowed`,
`project_root_missing`, `namespace_only` or `missing`, plus the origin, other copies, candidate
roots above the script and a hint sentence. With `--script`, diagnose replaces entry 0 by what
the target launch mode would prepend (the script's folder after resolving symlinks, or the
working directory for -m, -c and stdin) unless the interpreter runs in safe-path mode (-P or
PYTHONSAFEPATH), so the tool can be run from the project root. If the target runs with -P or
PYTHONSAFEPATH=1, run pathdoctor with the same flag (-P).

    $ PYTHONPATH=sandbox python pathdoctor.py app --script scripts/run.py
    launch: script (scripts/run.py)
    sys.path[0]: script dir -> '<fixture>/proj/scripts'
    module app: not importable
    sys.path kinds: script dir, other, stdlib zip, stdlib, lib-dynload, site-packages
    beside/above the script: <fixture>/proj
    verdict: project_root_missing
    hint: app is in <fixture>/proj, which is not on sys.path. Run 'python -m app.main' from
    there, set PYTHONPATH=<fixture>/proj, or insert that directory at the top of the script.

With the root on the path the same command reports `module app: found at
<fixture>/proj/app/__init__.py` and `verdict: importable`. The full output is in
`results/09_example.json`.

`sandbox/quickfix.py` is the six-line guard the article puts at the top of a script that must be
run by path: if it is run as `__main__` and has no package, insert `Path(__file__).resolve()
.parents[1]` at the top of sys.path. `sandbox/anchor.py` is the tolerant version: it walks up to
the nearest `pyproject.toml` (or another marker) and inserts that folder once.

## What it cannot tell you

- **One host, one kernel, one CPython.** Linux 6.12.123-guest-1.2 (x86_64), glibc 2.41, CPython
  3.12.16, 4 vCPUs. Windows and macOS path rules, CPython before 3.11 (no -P/PYTHONSAFEPATH),
  PyPy and network filesystems were not measured.
- **The .pth import lines, the zipapp and the editable install were measured only in the shapes
  probes 04 and 12 build** (one stdlib zipapp, one setuptools PEP 660 install). `pip install -e`
  needs the network for setuptools.
- **Timing rows are medians of 7 runs on this host**, not a benchmark of any application. Import
  rows time the import inside the child; startup rows time the child process from outside.
- **pathdoctor reads directories only.** A module inside a zip or zipapp archive, or behind a
  PEP 660 editable install (`_EditableFinder`), is not seen and reports as `missing` or
  `project_root_missing`.
- **A documentation quotation is not a measurement.** Every number comes from the recorded JSON;
  Python documentation pages, PEP 552 and seven CPython 3.12.16 stdlib source lines are quoted to
  explain them, with sha256 in `sources/downloads.json` and `sources/clients/manifest.json`.

Article: <https://techbobby.com/modulenotfounderror-script-folder-is-not-the-project-root/>
