# RuntimeError: cannot schedule new futures after interpreter shutdown — two executor flags, five messages

CPython 3.12 prints one short sentence for a pool that is already closed and a longer one
for a process that is shutting down. This playbook measures when each one appears: 14
message cells, 10 explicit-shutdown cells, 6 `shutdown(wait, cancel_futures)` drain
cells, 12 interpreter-exit ordering cells (atexit hooks, daemon and non-daemon threads
that submit after main returns on an idle, unused or busy pool), 7 `ProcessPoolExecutor`
cells (the cancel race repeated 30 times), 6 asyncio default-executor cells, 7 diagnostic
cells, 7 timing cells x 5 sessions x 9 rounds, 6 contention cells x 5 sessions x 9 rounds
x 200 calls per thread at 1, 4 and 8 caller threads, the `SubmitGate` close race x 5
runs, the 5 shell checks replayed 5 times each, and the two quick-fix snippets run as
scripts 5 times each, plus 41 quotations (15 documentation passages and 26 source lines)
verified against the saved copies. All on Linux 6.12.123-guest-1.2 (x86_64) with glibc
2.41 and CPython 3.12.16, every cell repeated 5 times unless stated.
`sandbox/executorshield.py` classifies the messages, reads a pool's flags and wraps
`submit()` in a close-aware gate; `sandbox/quickfix.py` holds two one-line wrappers.
48 pytest checks hold the records (39 replay, 9 live).

## Short answer

- **Two executor flags, five messages.** `ThreadPoolExecutor` and `ProcessPoolExecutor`
  check their own `_shutdown` (or `_shutdown_thread`) first and the module global
  `_shutdown` (or `_global_shutdown`) second, under one lock, so the message names which
  flag was set. The short `cannot schedule new futures after shutdown` comes from the
  pool's own flag; the long `cannot schedule new futures after interpreter shutdown`
  comes from the module flag. asyncio's default executor adds `Executor shutdown has been
  called`, a closed loop adds `Event loop is closed`, and a late lazy import inside
  `atexit` adds `can't register atexit after shutdown`. A failed thread initializer
  produces `A thread initializer failed, the thread pool is not usable anymore`
  (`BrokenThreadPool`).
- **Explicit shutdown is deterministic.** Every path after `shutdown()` raised the short
  message in all 5 runs: `submit()`, `map()`, another thread, a second `shutdown()`,
  `wait=False` and `cancel_futures=True`. `shutdown()` twice returned without error.
  `shutdown(wait=False)` returned in 0.01 ms while the 4 queued tasks still ran;
  `cancel_futures=True` cancelled 3 of 4.
- **Interpreter exit depends on who is still running.** `threading._register_atexit`
  hooks run before user `atexit` callbacks. A pool with an idle worker was marked closed
  before the hook runs and gets the short message; an unused pool gets the long one
  (`sys.is_finalizing()` was `no` in both). A daemon thread woke during the join on a
  busy pool and got the long message with `self._shutdown` and `is_finalizing()` both
  false. A non-daemon thread keeps the process alive but does not keep the pool open:
  after main returned, its `submit()` on an idle used pool got the short message and on
  an unused or busy pool the long one, so `join()` it in main before `shutdown(wait=True)`.
- **The Quick fix is one join.** The same worker thread with `time.sleep(0.05)` and no
  `t.join()` exits 0 with `RuntimeError: cannot schedule new futures after interpreter
  shutdown` on stderr (5/5 runs); add `t.join()` and it prints `2` with empty stderr
  (5/5 runs).
- **asyncio keeps its own flag.** `loop.shutdown_default_executor()` sets
  `_executor_shutdown_called` and makes both `run_in_executor(None, ...)` and
  `asyncio.to_thread()` raise `Executor shutdown has been called`; after `asyncio.run()`
  a saved loop raises `Event loop is closed`. A pending `to_thread` task at `asyncio.run()`
  exit was cancelled and done with empty stderr, waited 50.6 ms; a 0.03 s shutdown timeout
  returned in 30.4 ms and warned `The executor did not finishing joining its threads
  within 0.03 seconds.` while the thread kept running.
- **ProcessPoolExecutor is a race, not a queue.** Four queued tasks with
  `shutdown(wait=True, cancel_futures=True)` over 30 runs: 2 ran in 27 of 30, 3 ran in
  3 of 30; from 1 to 2 were cancelled. A child calling `os._exit(1)` broke the pool:
  the future raised `BrokenProcessPool: A process in the process pool was terminated
  abruptly while the future was running or pending.` and a later submit
  `BrokenProcessPool: A child process terminated abruptly, the process pool is not usable
  anymore`.
- **Exit code only changes on the main thread.** Uncaught exceptions in atexit,
  daemon and non-daemon threads print and exit 0; an uncaught `submit()` on the main
  thread exited 1.
- **Cost.** A `SubmitGate` round trip adds about 0.3 µs to a `submit().result()` round
  trip (13.755 µs raw against 14.039 µs through the gate); a rejected submit costs
  0.258 µs and `classify()` 0.300 µs. Under contention (1, 4, 8 caller threads) the gate
  added 17.8%, 12.6% and 16.0% to `submit()` latency and kept its per-call cost.
  `SubmitGate.close()` sets the closed bit under the lock and calls `shutdown()` after
  releasing it, so a task calling `submit()` while `close(wait=True)` joins it gets
  `None` at once (0.022 ms in 5 of 5 runs).

## What it measured

The 14 message cells (5 runs each, identical), classifier label from
`sandbox/executorshield.py`:

| Cell | Message | Kind |
|---|---|---|
| explicit `submit()`, `map()`, `wait=False`, `with` exit, double `shutdown()`, ProcessPool `submit()` | cannot schedule new futures after shutdown | after-shutdown |
| atexit hook, daemon thread, unused pool at exit | cannot schedule new futures after interpreter shutdown | after-interpreter-shutdown |
| `run_in_executor(None, ...)` / `to_thread()` after `shutdown_default_executor()` | Executor shutdown has been called | asyncio-executor-shutdown |
| `run_in_executor()` on a loop closed by `asyncio.run()` | Event loop is closed | loop-closed |
| lazy `ThreadPoolExecutor` import inside atexit | can't register atexit after shutdown | atexit-registration-closed |
| thread initializer raising | A thread initializer failed, the thread pool is not usable anymore | brokenthreadpool |

Explicit shutdown after `shutdown()` (10 cells x 5 runs, all identical): `submit()`,
`map()`, `submit()` after `wait=False`, after the `with` block, after double
`shutdown()`, after `cancel_futures=True`, from another thread and while iterating
`map()` all raise `cannot schedule new futures after shutdown`; `shutdown()` twice
returns without error; a control `submit()` before shutdown returned 7.

`shutdown(wait, cancel_futures)` with 4 tasks where the first holds the only worker:

| Cell | Returned after | Queued work |
|---|---:|---|
| `wait=True` | 50.3 ms | task finished |
| `wait=False` | 0.01 ms | future not done yet, result arrived later |
| `wait=False`, no cancel | 0.01 ms | all 4 queued tasks ran |
| `wait=False, cancel_futures=True` | 0.01 ms | 1 ran, 3 cancelled |
| `wait=True, cancel_futures=True` | 30.3 ms | 1 ran, 3 cancelled |

Interpreter-exit ordering (12 cells x 5 runs, all identical):

| Cell | Message or outcome | `self._shutdown` | `is_finalizing()` |
|---|---|---|---|
| atexit, used pool | cannot schedule new futures after shutdown | true | no |
| atexit, unused pool | cannot schedule new futures after interpreter shutdown | false | no |
| atexit, new executor (already imported) | cannot schedule new futures after interpreter shutdown | false | no |
| atexit, new executor (lazy import) | can't register atexit after shutdown | — | no |
| daemon wakes during join, used pool | cannot schedule new futures after interpreter shutdown | false | no |
| daemon creates a new pool | cannot schedule new futures after interpreter shutdown | — | no |
| daemon on an unused pool | cannot schedule new futures after interpreter shutdown | false | no |
| non-daemon thread, used idle pool, after main returns | cannot schedule new futures after shutdown | true | no |
| non-daemon thread, unused pool, after main returns | cannot schedule new futures after interpreter shutdown | false | no |
| non-daemon thread, busy pool, after main returns | cannot schedule new futures after interpreter shutdown | false | no |
| non-daemon thread waited | exit callback, 80.3 ms | — | no |
| non-daemon thread joined in main | future submitted | false | no |

ProcessPoolExecutor (7 cells x 5 runs, cancel race x 30): explicit `submit()` and
`with` exit raise the short message; atexit on an unused pool the long one, on a used
pool the short one; a daemon thread during exit gets the short one because the manager
thread converts the global flag first; `os._exit(1)` gives the BrokenProcessPool pair
above; the cancel race gave 2 ran in 27 of 30 and 3 ran in 3 of 30.

asyncio default executor (6 cells x 5 runs): after `shutdown_default_executor()`,
`run_in_executor(None, ...)` and `asyncio.to_thread()` raise `Executor shutdown has been
called`; a second `shutdown_default_executor()` returns without error and leaves the flag
true; a loop closed by `asyncio.run()` raises `Event loop is closed`; a pending
`to_thread` task was cancelled and done with empty stderr (50.6 ms); a 0.03 s timeout
returned in 30.4 ms with the warning `The executor did not finishing joining its threads
within 0.03 seconds.` and the task still finished later.

Diagnostics (7 cells x 5 runs):

| Cell | Exit code | stderr |
|---|---:|---|
| uncaught exception in atexit hook | 0 | 4 lines, `Exception ignored in atexit callback: ...` |
| uncaught exception in daemon thread | 0 | 8 lines, `Exception in thread Thread-1 (worker):` |
| uncaught exception in non-daemon thread | 0 | 8 lines |
| uncaught `submit()` on the main thread | 1 | 5 lines, `RuntimeError: cannot schedule new futures after shutdown` |
| exception retrieved from the future | 0 | empty |
| thread initializer failure | 0 | 6 lines, `Exception in initializer: ... ValueError: init boom` |
| worker thread name | 0 | empty |

Timing (7 cells x 5 sessions x 9 rounds, 45 samples each):

| Cell | median µs | min to max µs |
|---|---:|---:|
| raw `submit().result()` | 13.755 | 12.726 to 49.197 |
| `SubmitGate.submit().result()` | 14.039 | 12.822 to 29.104 |
| `SubmitGate.submit()` on a closed gate | 0.258 | 0.245 to 0.304 |
| `safe_submit()` on a closed pool | 1.506 | 1.422 to 1.646 |
| `classify()` on a message | 0.300 | 0.290 to 0.351 |
| `executor_state()` | 0.897 | 0.849 to 0.964 |
| new pool, one task, `shutdown()` | 71.079 | 48.944 to 168.888 |

Submit-only contention at 1, 4 and 8 caller threads (6 cells x 5 sessions x 9 rounds x
200 calls per thread, 4 worker threads): raw 2.725 / 2.77 / 2.69 µs against
`SubmitGate` 3.21 / 3.12 / 3.12 µs; throughput 249,520 / 206,612 / 215,489 calls/s raw
against 211,797 / 192,738 / 178,653 calls/s through the gate (17.8%, 12.6% and 16.0%
more latency; 15.1%, 6.7% and 17.1% lower throughput).

## Run it

    python3 -m pytest tests -q      # 48 checks: the module, every recorded cell, the
                                    # quotations, a live re-run of the shutdown paths
    python3 probes/00_download_sources.py  # fetch the docs pages and record sha256
    python3 probes/01_host.py       # interpreter, loop policy, default executor workers
    python3 probes/02_messages.py   # 14 message cells
    python3 probes/03_explicit.py   # 10 explicit-shutdown cells
    python3 probes/04_drain.py      # 6 shutdown(wait, cancel_futures) cells
    python3 probes/05_interpreter.py  # 12 exit-ordering cells
    python3 probes/06_process.py    # 7 ProcessPoolExecutor cells; cancel race x 30
    python3 probes/07_asyncio.py    # 6 asyncio default-executor cells
    python3 probes/08_diagnostics.py  # 7 stderr/exit-code cells
    python3 probes/09_sources.py    # verify 41 quotations (15 docs + 26 source)
    python3 probes/10_guard_example.py  # executorshield.py CLI, gate demo and the close race
    python3 probes/11_quickfix.py   # the five shell checks, replayed
    python3 probes/12_timing.py     # 7 timing cells x 5 sessions x 9 rounds
    python3 probes/14_contention.py  # SubmitGate vs raw submit() at 1, 4 and 8 caller threads
    python3 probes/15_snippets.py   # the two quick-fix snippets as scripts, 5 runs each

Requirements: Linux x86-64, CPython 3.12, pytest, bash for the shell replay. No
third-party packages. The live tests spawn child interpreters and start local thread and
process pools; nothing needs root or a network. `results/13_preexisting.json` is the
overlap check against the published posts; its probe is not part of this folder because
it reads the site's WordPress credential from the environment.

## Diagnose it

`sandbox/executorshield.py` is standard library only:

    import executorshield as shield
    shield.classify(exc)                  # one of the eight kinds, or not-executor-error
    print(shield.explain(exc))            # one log line: class, kind, message, owner, first change
    shield.executor_state(pool)           # shutdown, alive threads, queue size; starts nothing
    shield.safe_submit(pool, fn, *a)      # {"submitted": ..., "future": ..., "reason": ..., "message": ...}
    gate = shield.SubmitGate(pool)        # submit() returns None after close; stats() counts
    shield.join_executor(pool, timeout=5) # ThreadPoolExecutor only; anything else raises TypeError

    $ python3 sandbox/executorshield.py
    executor state: class=ThreadPoolExecutor shutdown=False alive_threads=0 queued=0
    sample: RuntimeError [after-interpreter-shutdown] cannot schedule new futures after interpreter shutdown | owner=... | first=...
    gate: SubmitGate.submit() returns None after close instead of raising

`classify(exc)` maps the eight shutdown strings: after-shutdown,
after-interpreter-shutdown, asyncio-executor-shutdown, loop-closed,
atexit-registration-closed, brokenthreadpool, brokenprocesspool and shutdown-timeout.
`SubmitGate.close()` sets the closed bit under the lock and calls `shutdown()` after
releasing it (so a task that submits while `close(wait=True)` joins it gets `None` at
once), and the class works as a context manager. A `None` return is a dropped job:
calling `.result()` on it raises `AttributeError`, so use the gate only for droppable
work, never for a log flush that must run. `join_executor()` calls
`shutdown(wait=False)`, joins worker threads up to the timeout and reports `threads`,
`alive`, `timed_out` and `elapsed_ms`; it accepts a `ThreadPoolExecutor` only. The two
quick-fix snippets are `sandbox/snippet_before.py` (no `t.join()`) and
`sandbox/snippet_after.py` (`t.join()`, then `shutdown(wait=True)`), both run as scripts
5 times each; `sandbox/quickfix.py` wraps `submit_or_none()` and `guarded_executor()`.

## What it cannot tell you

- **One host, one release build, one interpreter version.** Linux 6.12.123-guest-1.2
  (x86_64), glibc 2.41, CPython 3.12.16, 4 CPUs. No Windows, macOS (spawn start method),
  subinterpreters, free-threaded, Py_DEBUG, musl or third-party executors such as loky or
  dask, no `multiprocessing.Pool`, uvicorn or gunicorn worker exits, no container OOM
  kills. The ProcessPool default start method on this Linux host is fork.
- **The cancel race is a distribution, not a number.** Over 30 runs the ProcessPool
  `cancel_futures` count varied with how many futures the manager thread had already
  marked RUNNING and put on the call queue (2 ran in 27 of 30; 3 ran in 3 of 30).
- **The contention cells run `submit()` only under the GIL.** The gate adds a bounded
  per-call cost; the throughput figures are specific to this audit and are not a benchmark.
- **A documentation or source quotation is not a measurement.** Every number comes from
  the recorded JSON under `results/`; `sources/` holds the saved pages and source lines
  with sha256 in `sources/downloads.json`.

Article: <https://techbobby.com/runtimeerror-cannot-schedule-new-futures-after-interpreter-shutdown/>
