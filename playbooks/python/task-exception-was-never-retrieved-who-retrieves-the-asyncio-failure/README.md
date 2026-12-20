# Task exception was never retrieved: who retrieves the asyncio failure

Six scenario probes and a `taskguard` module against 36 cells and 1,260 fresh CPython 3.12.16
interpreters, plus a pending-task referrer check (2 cells, 35 runs each = 70 runs, outside the
36 cells): the warning, when it
fires, which calls silence it, and the lines that look like it.

## Short answer

- **A failed task is logged when its last reference is dropped, not when it raises.** With
  nothing holding it, the loop exception handler ran 0.030 to 0.058 ms after the raise line
  (median 0.037 ms). A task kept in a list for 50 ms warned at 50.2 to 50.3 ms after the raise.
- **Reading the outcome is one call.** `await task`, `task.exception()`, `task.result()` and a
  done callback that calls `task.exception()` each logged 0 warnings, as did an awaited
  `gather()`, `gather(return_exceptions=True)`, `TaskGroup` and a second await. A callback that
  ignores the task still warned at the drop, 20.2 ms after the raise.
- **`cancel()` on a finished task clears the log flag before the state check.** The
  `cancel_after_done` cell returned `false` and logged 0 warnings even though nothing read the
  exception. Use `task.exception()` or `task.result()`, not `cancel()`.
- **A discarded `gather()` retrieves each child's exception and leaves the warning on the
  future it returns.** The child task stays silent; the abandoned `_GatheringFuture` warns as
  `_GatheringFuture exception was never retrieved`. Kept 50 ms and dropped, it warns 50.3 to
  50.4 ms after the raise.
- **`shield()` after an outer cancel leaves the inner task unread.** Cancelling the outer future
  runs `remove_done_callback(_inner_done_callback)` while the inner task is pending, so the
  inner failure warned 0.081 to 0.139 ms after the inner raise.
- **Cancelling an await cancels the awaited task; cancelling `asyncio.wait()` does not.** The
  direct await propagated cancellation and logged 0 warnings. A cancelled `wait()` left the
  inner task running with no reader and logged 1 warning per run, 0.062 to 0.154 ms after the
  inner raise.
- **Three other lines share the same handlers and context vocabulary.** `Task was destroyed
  but it is pending!` carries `message, task`; `unhandled exception during asyncio.run()
  shutdown` carries `exception, message, task`; `_GatheringFuture exception was never
  retrieved` takes the freed object's class name. Match the suffix `exception was never
  retrieved`, not the word `Task`.
- **The eager task factory has one more delay.** An eager task that fails before its first
  await waited for `gc.collect()`: the handler ran 1.414 to 2.125 ms after the collect when
  created through `asyncio.create_task()`. `loop.create_task()` and `ensure_future()` used
  directly warned 0.027 to 0.043 ms and 0.027 to 0.116 ms after the raise.
- **The default handler writes one ERROR record and six stderr lines.** A custom exception
  handler replaces both: the handler ran once and stderr had 0 lines.

## Run it

    python3 -m pytest tests -q

    55 passed in 0.65s

No third-party packages beyond `pytest`; the module and tests use the standard library and need
Python 3.12 with the C `_asyncio` accelerator. Every probe starts a fresh interpreter per run
and writes one JSON record under `results/`:

    for n in 01_host 02_retrieval 03_loop 04_handler 05_await_cancel 07_eager 08_pending_refs 06_sources
    do
        python3 "probes/$n.py" || exit 1
    done

Layout:

    sandbox/taskguard.py   the keeper, classifier, warning parser, audit and default reporter
    probes/                six scenario probes, the case runner and the referrer check
    results/               the recorded JSON the tests read (01 to 08)
    tests/                 pytest, including the live interpreter cases and the quotation record
    sources/               CPython 3.12.16 asyncio sources and the saved docs.python.org 3.12 pages

## Classify an exception you already have

`taskguard` takes the context dict a loop handler receives and the stderr block the default
handler prints:

    python3 -c "import sys; sys.path.insert(0,'sandbox'); import taskguard as tg; print(tg.classify_context({'message':'_GatheringFuture exception was never retrieved'}))"
    future_exception_unretrieved

`parse_warning()` reads the first two lines of the block and returns the task name, coroutine,
definition site and exception text:

    python3 -c "import sys; sys.path.insert(0,'sandbox'); import taskguard as tg; print(tg.parse_warning('Task exception was never retrieved\nfuture: <Task finished name=\'Task-2\' coro=<fail() done, defined at /srv/jobs.py:12> exception=ValueError(\'boom\')>'))"
    {'kind': 'task_exception_unretrieved', 'owner_line': "future: <Task finished name='Task-2' coro=<fail() done, defined at /srv/jobs.py:12> exception=ValueError('boom')>", 'name': 'Task-2', 'coro': 'fail()', 'defined_at': '/srv/jobs.py:12', 'exception': "ValueError('boom')"}

`audit_source()` lists `create_task()`, `ensure_future()` and `gather()` calls written as bare
expression statements, where nothing can await or read the result:

    >>> import taskguard as tg
    >>> tg.audit_source("import asyncio\nasync def main():\n    asyncio.create_task(job())\n")
    [{'line': 3, 'call': 'create_task', 'reason': 'discarded_result'}]

## What it measured

36 cells, 35 fresh CPython 3.12.16 interpreters per run, 1,260 runs on Linux
6.12.118-guest-1.2 x86_64 (4 CPUs, gc thresholds 700/10/10, `asyncio.Task` is
`_asyncio.Task`). Timing ranges are min to max; medians appear where labelled.

Seventeen retrieval paths, 35 runs each:

| Path to the failure | Warnings per run | What the handler received |
|---|---|---|
| `await task` | 0 | nothing |
| `t.exception()` 20 ms after the failure | 0 | nothing |
| `t.result()` raises and is caught | 0 | nothing |
| `add_done_callback` reads `t.exception()` | 0 | nothing |
| `await gather(fail(), fail())` | 0 | nothing |
| `gather(..., return_exceptions=True)` awaited | 0 | nothing; the list holds both `ValueError` objects |
| `TaskGroup` with two failing tasks, caught | 0 | nothing; the caught `ExceptionGroup` holds 2 exceptions |
| `await task` twice | 0 | nothing; both awaits raise `ValueError` |
| `create_task(fail())` discarded | 1 | `Task exception was never retrieved`; keys `exception, future, message` |
| `create_task(fail_later(0.05))` discarded | 1 | same message, at the raise 50.4 ms later |
| kept in a list, dropped after 50 ms | 1 | same message, at the drop 50.3 ms after the raise |
| `add_done_callback` that ignores the task | 1 | same message, at the drop 20.2 ms after the raise |
| `t.cancel()` after `t` finished, then dropped | 0 | nothing: `cancel()` returns `false` and clears the flag |
| `gather(fail(), fail())` discarded | 1 | `_GatheringFuture exception was never retrieved` |
| `gather` kept 50 ms, then dropped | 1 | same `_GatheringFuture` message, at the drop |
| `shield(inner)` outer cancelled, inner dropped | 1 | `Task exception was never retrieved`; `ValueError('shield-boom')` |
| debug mode on, discarded `create_task` | 1 | same message; keys include `source_traceback` (10 frames) |

Other cells:

| Cell | Handler calls per run | Handler call after |
|---|---|---|
| `bare` | 1 | raise: 0.030 to 0.058 ms (median 0.037 ms) |
| `kept_then_del` | 1 | raise: 50.2 to 50.3 ms; delete: 0.100 ms |
| `callback_ignores` | 1 | drop: 20.2 ms after the raise |
| `cancel_after_done` | 0 | nothing; `cancel()` returned `false` |
| `shield_cancelled` | 1 | inner raise: 0.081 to 0.139 ms |
| `await_cancel_wait` | 1 | inner raise: 0.062 to 0.154 ms |
| `queue_gc` | 1 | `gc.collect()`: 1.7 to 3.3 ms |
| `run_exit_stubborn` | 1 | cancellation caught: 0.045 to 0.089 ms (median 0.057 ms) |
| `run_until_complete` | 1 | raise: 0.033 to 0.061 ms (median 0.040 ms) |
| `eager_discarded` | 1 | `gc.collect()`: 1.414 to 2.125 ms |
| `eager_kept_del` | 1 | `gc.collect()`: 1.565 to 2.954 ms |
| `eager_loop_create` | 1 | raise: 0.027 to 0.043 ms |
| `eager_ensure_future` | 1 | raise: 0.027 to 0.116 ms |
| `eager_after_suspend` | 1 | raise: 0.088 to 0.155 ms |
| `default_logger` | 1 ERROR on logger `asyncio` | message starts `Task exception was never retrieved` |
| `default_stderr` | 6 stderr lines in every run | message, repr, traceback |
| `custom_handler_suppresses` | 1 | handler called; stderr 0 lines |

The pending-task referrer check (`results/08_pending_refs.json`, 2 cells x 35 runs = 70 runs,
outside the 36 cells) found one
direct referrer of the pending task in `queue_cycle`: the bound `task_wakeup` method. The chain
is `Task -> coroutine -> Queue -> _getters -> Future -> _callbacks -> task_wakeup -> Task`; the
loop's `_ready` deque and `_scheduled` heap held 0 handles for that future. In `sleep_timer` the
waiter future is an argument of a `TimerHandle` in the loop's `_scheduled` heap (1 handle in
every run), and the task stayed alive through `gc.collect()` until cancelled.

## Hold the task and read it once

`TaskKeeper` stores a strong reference, attaches a done callback that calls `task.exception()`,
removes the task, counts `ok` / `cancelled` / `failed`, and passes a failure to `on_error`.
`probes/example_keeper.py` wires the default reporter:

    import asyncio
    import taskguard

    async def fetch(name):
        await asyncio.sleep(0.01)
        if name == "orders":
            raise ConnectionError("upstream closed")

    async def main():
        keeper = taskguard.TaskKeeper(on_error=taskguard.report_task_error)
        keeper.spawn(fetch("orders"), name="orders")
        keeper.spawn(fetch("invoices"), name="invoices")
        print("pending before drain:", keeper.pending)
        print("drain:", await keeper.drain(timeout=5.0))

    asyncio.run(main())

`report_task_error()` writes one ERROR record on the `taskguard` logger with the task name and
the exception traceback at failure time, so the finalizer prints nothing later. `drain()`
optionally cancels what is left, waits with a default timeout of 5.0 seconds, and reports how
many tasks were ok, cancelled, failed or still pending.

### The module

- `TaskKeeper.spawn(coro, name=...)` creates the task, stores it, attaches `_done` and returns it.
- `TaskKeeper._done(task)` removes the task, reads `task.exception()` for any non-cancelled task
  and calls `on_error(task, exc)` inside a `try` / `except Exception` block.
- `TaskKeeper.drain(cancel=False, timeout=5.0)` returns the counts changed during the wait.
- `classify_context(context)` names the four messages and an `other` fallback.
- `parse_warning(text)` reads the first two lines of the default block.
- `audit_source(source)` lists discarded scheduling calls as `{line, call, reason}`.
- `report_task_error(task, exc)` is the default `on_error`.

`TaskKeeper` also works as a backstop beside a loop exception handler: route unknown context
through `classify_context()`, and for an unretrieved failure log `task.get_name()` from
`context["future"]` before the task is dropped. Calling `task.exception()` only in that handler
silences the line at the free, which may be hours after the failure.

## What it cannot tell you

- One host, one interpreter: CPython 3.12.16 on Linux 6.12.118-guest-1.2, C `_asyncio.Task`
  and `_asyncio.Future`, one loop, one thread. Not measured: uvloop, Windows ProactorEventLoop,
  free-threaded builds, Python 3.11, 3.13 or 3.14, PyPy, the pure-Python Task at runtime, and
  loops shared across threads.
- The timings are thirty-five-run medians with min to max ranges on one host, not a
  distribution or a benchmark.
- The source quotations in `sources/` are CPython 3.12.16 reference and accelerator code plus
  docs.python.org 3.12 pages. The C finalizer is what the tested interpreter executes; the
  Python files show the guard and keys. The cyclic-garbage fix quoted in
  `sources/cpython/asyncio/base_events.py` (gh-128552) is listed in the 3.12.9, 3.13.2 and
  3.14.0a4 changelogs and is in the 3.12.16 source here, but 3.13 and 3.14 were not run.
- The `probes/06_sources.py` check verifies 30 quotations (23 code, 7 documentation) against
  the copies in `sources/`.

## Article and records

The folder is the article's download: six probes, the pending-task referrer check, `taskguard`,
the tests, the recorded JSON, the CPython sources and the saved documentation pages.

Article: <https://techbobby.com/task-exception-was-never-retrieved-who-retrieves-the-asyncio-failure/>

Records archive (58 files, 244,592 bytes, SHA-256
`4c3dcb8dc67d530e8c49986d80b5380f58a92061c3662cea676fd2822de3294e`):
<https://techbobby.com/wp-content/uploads/2026/12/async-task-records-7.zip>
