# RuntimeError: There is no current event loop in thread 'MainThread'

Eight contexts (fresh main thread, after `asyncio.run()`, after `set_event_loop(None)`,
a closed current loop, inside a coroutine, a worker thread, a worker with its own loop, a
worker that sets a loop while main has none), five fresh interpreters each (40 runs): 4
raised, 4 returned a loop, and all 8 cells were identical in 5 of 5 runs. Eight slot
operations (three `get_event_loop()` calls, run-then-get, get-then-run, a closed loop,
`set_event_loop(None)`, nested `asyncio.run()`, two `Runner.run()` calls, two
`asyncio.run()` calls) x 5 = 40 runs show what fills and what clears the thread-local
slot. Seven thread cases x 5 = 35 runs show the message names the thread (`'worker-a'`,
`'worker-b'`, `'ThreadPoolExecutor-0_0'`, `'asyncio_0'`). Six ways to get a loop, 1,000
calls in five fresh processes each (30,000 calls): a cached `get_event_loop()` 0.204 µs
per call, `run_until_complete()` on a held loop 7.216 µs, a reused `Runner` 10.182 µs,
`new_event_loop()` + `close()` 16.668 µs, `asyncio.run()` 47.716 µs and a fresh `Runner`
per call 47.342 µs. The same 12 comparison cases ran under CPython 3.12.16 and a
standalone CPython 3.14.10 (120 runs): 4 cases differ, and the first `get_event_loop()`
in a fresh main thread raises on 3.14 where 3.12 returns a loop with one
`DeprecationWarning`. Changing line 10 of the 19-line Quick fix script from
`asyncio.get_event_loop().run_until_complete(fetch())` to `asyncio.run(fetch())` takes it
from exit 1 to exit 0 in 5 of 5 runs. `sandbox/loopguard.py` is the small module (32
checks x 5 runs, 32 of 32 as expected), and 49 pytest checks hold the records and the
module.

Article: <https://techbobby.com/runtimeerror-no-current-event-loop-in-thread-mainthread/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    49 passed

CPython 3.12 with pytest 8.3.4, standard library only; nothing needs the network. The 49
checks are 15 replay checks (`tests/test_records.py`) that compare the recorded JSON under
`results/` with the figures the article prints, and 34 module checks
(`tests/test_loopguard.py`) that exercise `sandbox/loopguard.py` on real loops and
threads. `probes/` holds the harness that wrote every record; the probes are not run in
CI. `probes/10_preexisting.py` is not shipped here because it calls the blog's REST API
with a credential; its record `results/10_preexisting.json` is shipped because a test
reads it. `probes/12_py314.py` and `probes/14_threadnames.py` need the 3.14 interpreter
under `.pythons/` (a standalone build installed with `uv python install 3.14` on the
measurement host); the two records keep that interpreter's path relative to the project.

## Expected output

    $ python3 sandbox/snippet_before.py
    first: pong
    RuntimeError: There is no current event loop in thread 'MainThread'.
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    first: pong
    second: pong
    $ echo $?
    0

The Before script works when its second call is the first thing a fresh process does
(exit 0, a `DeprecationWarning`), and fails after an earlier `asyncio.run()` cleared the
slot. The After script replaces line 10 only. `sandbox/snippet_worker.py` runs a coroutine
in a worker thread with `asyncio.run()` (`main: pong` / `worker: pong`),
`sandbox/snippet_runner.py` runs two coroutines on one `asyncio.Runner` loop, and
`sandbox/snippet_explicit.py` creates, sets and closes a loop by hand.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_contexts.json`) | 8 contexts x 5 fresh interpreters = 40 | 8 of 8 identical; fresh main returns one loop with 1 `DeprecationWarning`, same object on the second call; after `asyncio.run()`: `RuntimeError: There is no current event loop in thread 'MainThread'.`; closed loop stays current then `run_until_complete()` says `Event loop is closed`; a worker thread raises with its own name |
| Experiment B (`results/03_policy.json`) | 8 slot operations x 5 fresh interpreters = 40 | 8 of 8 identical; 3 calls produce 1 warning; get-then-run leaves the auto-created loop open; with warnings as errors the first call raises the warning; nested `asyncio.run()` says `asyncio.run() cannot be called from a running event loop`; `Runner` runs twice on one loop and clears the slot on exit |
| Experiment C (`results/04_threads.json`) | 7 thread cases x 5 fresh interpreters = 35 | 7 of 7 identical; `'worker-a'`, `'worker-b'`, `'ThreadPoolExecutor-0_0'`, `'asyncio_0'`; two workers with one loop each do not collide |
| Experiment D (`results/05_cost.json`) | 6 loop APIs x 5 fresh processes x 1,000 calls = 30,000 calls, plus 100 live loops in 5 processes | cached `get_event_loop()` 0.204 µs, `run_until_complete()` 7.216 µs, reused `Runner` 10.182 µs, `new_event_loop()`+`close()` 16.668 µs, `asyncio.run()` 47.716 µs, fresh `Runner` 47.342 µs; one live loop holds 3 descriptors (1 eventpoll, 2 sockets) and 3,964.2 traced bytes |
| Python 3.14 (`results/12_py314.json`) | 12 cases x 5 fresh interpreters x CPython 3.12.16 and 3.14.10 = 120 | 12 of 12 identical in each column; 4 cases differ (fresh main `get_event_loop()`, the Before line as first call, get-then-run, a worker that sets its own loop); 3.14 raises on the first call with 0 warnings; `asyncio.run(noop(), loop_factory=asyncio.new_event_loop)` left a stored loop current on both versions |
| `run_coroutine_threadsafe()` (`results/13_extras.json`) | 2 cases x 5 fresh interpreters = 10, `future.result(timeout=0.3)` | called from the loop's own thread: `TimeoutError` at median 300.2 ms with the future still pending; called from another thread: `pong` in median 0.2 ms |
| Thread names (`results/14_threadnames.json`) | stdlib threaded HTTP server, 5 fresh interpreters x 2 versions = 10 | `There is no current event loop in thread 'Thread-1 (process_request_thread)'.` 5 of 5 identical on 3.12.16 and on 3.14.10 |
| Quick fix (`results/06_quickfix.json`) | 5 layouts x 5 fresh interpreters = 25 | before exit 1 in 5 of 5; after exit 0 prints `first: pong` / `second: pong` in 5 of 5; fresh-process control exits 0 with the warning; worker layout `main: pong` / `worker: pong`; runner layout `first: pong` / `second: pong` / `same_loop: True` |
| Module (`results/08_module.json`) | loopguard.py 32 function checks x 5 fresh interpreters = 160, plus five stress runs | 32 of 32 as expected every run, 32 identical; stress 50 rounds of 200 coroutines per process, 1,000 total, 0 errors, median 18.6 ms (17.1–20.1) |
| Edge cases (`results/09_edges.json`) | 18 cases x 5 fresh interpreters = 90 | 18 of 18 identical: hierarchy is plain `RuntimeError`, thread name with a space, warnings as errors, `Runner is closed`, nested runner guard, non-coroutine argument, close twice, close the running loop, loop_factory hook |
| Sources (`results/07_sources.json`, `results/11_upstream.json`) | 20 documentation passages (Python 3.12 and 3.14 asyncio docs, what's new 3.14) and 12 CPython source ranges (3.12.16 and 3.14.10) | 32 of 32 verified verbatim against `sources/`; 13 of 13 files byte-identical to the live copies and 32 of 32 quotations present |

## Read an error you already have

`sandbox/loopguard.py` is one standard-library module.

- `classify(exc)` maps the loop-related `RuntimeError` messages to `no_current_loop`,
  `no_running_loop`, `closed_loop`, `nested_run`, `already_running`, `another_running`,
  `stopped_early` or `other`. A `ValueError` that merely contains the words is `other`.
- `run(coro)` takes a coroutine and calls `asyncio.run()`, returning its result;
  `running_loop()` calls `asyncio.get_running_loop()`.
- `run_in_thread(factory, name=None)` runs `factory()` in a new thread with
  `asyncio.run()`, using the given name or `loopguard-<count>`, and re-raises the
  thread's exception in the caller, `CancelledError` included.
- `thread_loop()` is a context manager that creates a loop, makes it current in this
  thread, and in `finally` cancels unfinished tasks (`cancel_pending`), clears the slot
  with `set_event_loop(None)` and closes the loop. A loop that was current before
  entering is not restored.
- `run_sequential(factories)` runs several coroutine factories one after another on a
  single `asyncio.Runner` loop.
- `cancel_pending(loop)` cancels unfinished tasks on a loop and waits for them; it
  refuses a loop that is running. `shutdown(loop)` calls it, clears the slot and closes
  the loop.

## What it cannot tell you

- One Linux host (kernel 6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41) and one default
  Unix event loop policy. Two CPython versions ran on it: the host's 3.12.16 (GCC 14.2.0)
  and a standalone 3.14.10 (Clang 23.1.3) installed with `uv`. Not measured: Windows,
  macOS, Python 3.13, uvloop, custom policies, free-threaded builds, Jupyter runners,
  signal handling and real servers.
- Five runs per cell are five runs, not a guarantee, and every timing is wall time on a
  shared 4-CPU host: read the cost table as an order of magnitude, not a benchmark.
- The thread name in the message depends on the thread: Python 3.10 and later append the
  target function's name to an unnamed thread, so the number and suffix in
  `'Thread-1 (process_request_thread)'` come from the standard library's threaded HTTP
  server as it was started here. Flask's development server and Streamlit's
  `ScriptRunner.scriptThread` are public examples, not measurements in this playbook.
- The probes write their JSON into `results/` when rerun; the numbers here are the
  recorded ones. A different interpreter or policy can change which calls raise.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages
and the source line extracts under `sources/` are third-party material kept for quotation
checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
