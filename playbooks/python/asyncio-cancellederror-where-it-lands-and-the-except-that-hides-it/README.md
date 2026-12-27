# asyncio.CancelledError — where it lands, and the except that hides it

One cancelled task read through 32 fork-isolated cancellation cells, ten await points, nine
caller cells, five after-the-first-cancel cells and eight state cases, five runs each on one
Linux host, plus the `cancelscope.py` module that names the gate behind
`asyncio.CancelledError`.

Article: <https://techbobby.com/asyncio-cancellederror-where-it-lands-and-the-except-that-hides-it/?v=4>

## Short answer

- **`asyncio.CancelledError` is a `BaseException` thrown into the coroutine at its next
  suspending await, not a stop signal at the `cancel()` call.** 32 cells x 5 forked runs gave
  14 CancelledError, 10 returned, 2 TimeoutError, 2 ExceptionGroup, 1 ValueError, 2 with no
  exception and 1 destroyed-pending warning, every cell identical in 5 of 5 runs. An await
  that returns at once (a finished Future, a `Queue.get()` with an item ready) never yields,
  so the cancel waits for the next await that suspends. A blocking `time.sleep(0.1)` delayed
  delivery: a thread requested `cancel()` at 20.3 to 20.4 ms, and the error arrived at 100.7 to
  100.8 ms from the start of the call, which is 80.3 to 80.4 ms after the request.
- **A bare `except:` or `except BaseException:` that returns leaves `cancelled()` False and
  `cancelling()` at 1**, and `except Exception:` never runs at all (`swallow_bare_except`
  returned `swallowed`; `catch_exception_only` ended CancelledError). `task.uncancel()` is what
  brings `cancelling()` back to 0; `catch_uncancel_reraise` re-raised with cancelled True and
  `cancelling()` 0.
- **`asyncio.timeout()` converts only the cancel it caused.** `timeout_cm_expired` raised
  TimeoutError at 50.3 to 50.6 ms with `cancelling()` 0; a body that catches CancelledError
  inside the block returns instead and hides TimeoutError (`timeout_cm_swallow`, `cancelling()`
  0). `wait_for` returns the inner's late value when the inner suppresses the cancel
  (`wait_for_inner_swallows`, returned `late-result` at 100.6 to 100.8 ms). `shield` leaves its
  inner task running when the outer is cancelled, and `TaskGroup` cancels its siblings
  (`taskgroup_one_fails`: ExceptionGroup with 1 sub-exception, siblings cancelled True;
  `taskgroup_child_swallows` waited 110.6 to 110.8 ms for a swallowing sibling).
- **`gather()`'s two cancel directions differ.** Cancelling the gather itself cancels every
  child (`gather_outer_cancel`); a cancelled or failed child leaves its sibling pending
  (`gather_child_cancelled`, `gather_one_fails`: sibling cancelled False).
- **Eight state cases x 5 runs back the handlers.** The corrected shield handler
  (`await asyncio.shield(inner_task)`, then re-raise) ended cancelled True, `cancelling()` 1,
  inner result `inner-done`, in 70.1 ms; with the plain `await inner_task` the same handler
  still holds for one cancel. A second cancel arriving during the handler is where the outer
  `shield()` matters (`shield_second_cancel_in_handler`): plain `await inner_task` cancels the
  inner too (inner cancelled True), while `await asyncio.shield(inner_task)` lets it finish
  (inner cancelled False, result `inner-done`, cancelled True, `cancelling()` 2).
  `return await inner_task` alone is the swallowed cancel (cancelled False, cancelling() 1);
  call `task.uncancel()` first to return the value on purpose (`shield_return_inner_uncancel`:
  returned `inner-done`, cancelling() 0). A TimeoutError can still carry `cancelling()` 1 after
  one swallowed cancel (`timeout_prior_cancel`: 1 on entry and at exit; a normal return reports
  0, `normal_return_no_cancel`). A `try/except asyncio.CancelledError` around the await also
  swallows your own caller's cancel (`caller_try_except_cancel`: returned `swallowed-outer`,
  waiter cancelled False, cancelling() 1) while `gather(return_exceptions=True)` keeps it
  (`caller_gather_keeps_cancel`: CancelledError, waiter cancelled True). And
  `gather(return_exceptions=True)` returns a real cleanup failure as a list item
  (`gather_hides_real_exception`: `ValueError: cleanup failed`, cancelled False, cancelling() 1).
- **Ten await points wake at once; one thread does not.** The spread pass (10 await points x 5
  sessions x 5 runs = 250 values) has a median of 5.30 µs for `Event().wait()` (4.28 to 10.12)
  and 25.42 µs for a gather of two sleeps (17.80 to 31.81). `run_in_executor` cancelled the
  task in 14.32 µs, but its `time.sleep(0.1)` in the worker thread ran to the end, 100.1 ms
  after cancel.

## Run it

    python3 -m pytest tests -q

    38 passed in 1.42s

No third-party packages: the module and tests use the standard library, and Python 3.12 on
Linux is enough. The tests replay the recorded JSON under `results/`, verify every quotation in
`sources/`, exercise `cancelscope.py` and run its CLI in child interpreters, run the two
quick-fix scripts in child interpreters, run the three-line gather loop from the quick fix
against a cancelled and a failing worker, and re-run two groups of cancellation cells live in
forked child processes (`tests/test_live.py`). The probes under `probes/` are the harness that
produced the records; they need Linux x86-64 and CPython 3.12 with nothing else.

## Classify a CancelledError you already have

`sandbox/cancelscope.py` is standard library only: `from_text()` rebuilds the exception a
traceback or log line names (`asyncio.exceptions.CancelledError` with an optional message,
`TimeoutError`, `Task was destroyed but it is pending!`, or `unhandled errors in a TaskGroup (N
sub-exceptions)` and its `ExceptionGroup: ...` form; a traceback pipe prefix `  | ` and an
`ERROR:asyncio:` logging prefix are stripped first), `kind_of()` returns the family,
`read_state()` normalises the flags, `from_task(task)` reads `cancelled()`, `cancelling()` and
`returned` from a finished Task or Future, `gate()` maps the state to one of 13 labels and
`explain()` returns the class, kind, message, state, gate and action. The 12 non-`other` gates
are checked 1:1 against the measured cells by `sandbox/measured_states.py` and
`tests/test_states.py`.

    $ python3 sandbox/cancelscope.py
    CANCELLED: gate unhandled-cancel
    CANCELLED: gate swallowed-cancel
    TIMEOUT: gate timeout-elapsed
    PENDING_DESTROYED: gate destroyed-pending

    $ python3 sandbox/cancelscope.py --text "asyncio.exceptions.CancelledError" --cancelled no --cancelling 1 --returned
    CANCELLED: gate swallowed-cancel - the coroutine caught CancelledError and returned a value: ...

    $ python3 sandbox/cancelscope.py --json --text "unhandled errors in a TaskGroup (1 sub-exception)"
    {"action": "...", "cancelled": null, "cancelling": 0, "class": "ExceptionGroup", "gate": "group-exception", ...}

`--text` with `--cancelled`, `--cancelling`, `--returned`, `--reraised` and `--scope`
(`timeout`, `wait_for`, `shield`, `gather`, `gather-child`, `taskgroup`) prints one line; without
`--text` it prints the four samples. Anything that is not a cancellation line exits 2. `gate()`
and `explain()` read only the flags the caller passes: a wrong flag gives a wrong gate, and
`scope` and `reraised` cannot be read from a Task, so `from_task()` still asks the caller for
them.

## Quick fix

Two scripts in `sandbox/`, 21 and 23 lines. From line 17 the fixed script replaces `await task`
with a gather loop:

    for r in await asyncio.gather(task, return_exceptions=True):
        if isinstance(r, Exception):
            raise r

Before, the script prints `cleanup ran` and a traceback whose last line is
`asyncio.exceptions.CancelledError`, exit 1; after, both lines and exit 0, identical in 5 of 5
runs each. The check in the loop is the caution in code: `gather(return_exceptions=True)`
returns a real failure raised in cleanup as a list item (`gather_hides_real_exception`), and a
`CancelledError` is a `BaseException`, so a cancel passes and a `ValueError` is raised. A bare
`try/except asyncio.CancelledError` around the await also works, but it catches your own
caller's cancel as well (`caller_try_except_cancel`).

## What it measured

Host: Linux `6.12.123-guest-1.2`, x86-64, 4 CPUs, glibc 2.41, uid 1000, CPython 3.12.16 with
the default event loop. Loopback only for the stream cell; every cell ran in its own forked
child through `asyncio.run()`.

| Group | Cells | What it holds |
|---|---:|---|
| Delivery | 8 | awaiting, not started, done, blocking time.sleep, message, cancel twice, self-cancel, finally cleanup |
| Swallow | 8 | bare except, BaseException, Exception control, re-raise, uncancel return, uncancel re-raise, keep waiting, return later |
| Helper (scope) | 15 | asyncio.timeout x4, wait_for x2, shield x2, gather x4, TaskGroup x3 |
| Leak | 1 | pending task dropped and garbage collected (destroyed warning) |
| Await points | 10 | sleep, Event.wait, Queue.get, Lock, Semaphore, Condition.wait, bare Future, gather of two sleeps, StreamReader.read, run_in_executor |
| Caller | 9 | await, await twice, result(), exception(), cancel() after done, cancelled()/cancelling(), another task awaits it, asyncio.run leftover |
| After the first cancel | 5 | await in cleanup then re-raise, second cancel in cleanup, uncancel then keep awaiting, shield then await inner, second cancel after swallow |
| State cases | 8 | shield handler and re-raise, its uncancel() variant, TimeoutError at cancelling() 1, normal return, caller try/except vs gather, gather ValueError list item, second cancel during the shield handler |

- Spread pass (the latency standard: 10 await points x 5 sessions x 5 runs = 250 values, median
  µs with min to max): Event.wait 5.30 (4.28 to 10.12), Future 5.33 (4.13 to 10.57), Queue.get
  5.47 (4.66 to 10.35), sleep(10) 6.93 (4.82 to 13.87), Semaphore 7.38 (5.43 to 12.82),
  Condition 7.88 (5.08 to 15.37), StreamReader.read 8.31 (6.87 to 12.77), Lock 10.01 (5.40 to
  13.75), run_in_executor 15.33 (12.54 to 20.52), gather of two sleeps 25.42 (17.80 to 31.81).
  A separate microbenchmark pass (10 cells x 5 sessions x 9 rounds = 450 values) is reference
  only and never mixed with these: explain() 1.73 µs, gate() 0.74 µs, from_text() 0.86 µs,
  kind_of() 0.16 µs, recorded in `results/12_timing.json`; it also measures six cancel
  operations from 13.18 µs (`wait_for` with timeout 0 to TimeoutError) to 33.7 µs (`TaskGroup`
  with one ValueError child).
- `results/` holds the probe records (`01_host`, `02_cells`, `03_awaitables`, `04_caller`,
  `05_spread`, `06_sources`, `07_module`, `08_quickfix`, `10_snippets`, `12_timing`,
  `14_after_cancel`, `15_state_cases`); `sources/` holds the 23 Python 3.12 documentation
  passages and 27 CPython 3.12.16 source line ranges with `downloads.json` (sha256) — 50
  verified quotations in all.

## What it cannot tell you

- One host, one CPython build (3.12.16) and one default event loop. Not measured: another
  patch level, Python 3.13 (whose `uncancel()` rescinds a pending cancel), Windows or macOS,
  uvloop or Trio, a free-threaded build and production load.
- `gate()` and `explain()` never inspect a Task: a flag passed wrongly gives a wrong gate. A
  task that returned without ever being cancelled reads the same state as an uncancel-kept one.
- The latency figures describe a cancel on an idle VM and are medians of 25 values per point,
  not a benchmark.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
CPython 3.12.16 source extracts under `sources/` are third-party material kept for quotation
checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
