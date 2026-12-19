# Gunicorn WORKER TIMEOUT: a stale heartbeat, one SIGABRT, then SIGKILL

Eight probes and a `workerwatch` module against private Gunicorn 27.0.1 servers on loopback
(sync, gthread and `uvicorn.workers.UvicornWorker`): 28 cells and 170 runs, with the
heartbeat file read through `/proc/<pid>/fd` on both sides of the abort.

## Short answer

- **The arbiter checks a file, not a request.** A sync worker's heartbeat is the mtime of a
  temp file it touches only between requests. With `--timeout 1` a 3.0 s request froze the
  stamp, and `WORKER TIMEOUT` arrived at the setting plus 0 to 1 s (1,000 to 2,000 ms;
  median 1,459.0 ms over five phases), never at exactly one second. Raising the setting
  moves the floor by the same amount.
- **A request just over the setting is a phase draw, not a deadline.** A 1.1 s request under
  `--timeout 1` answered 200 in 4 of 5 runs and was killed once, at about 1.06 s
  (1,057 ms). A request a full second over the setting is killed every time.
- **The kill is two-staged.** The stock sync worker's SIGABRT becomes `SystemExit(1)`. If
  headers are unsent the client gets a 244-byte 500, the process leaves with status 0, and a
  replacement boots about 22 ms after the timeout line. A worker that ignores SIGABRT is
  sent SIGKILL one arbiter tick later (1,001.6 ms); the log then says
  `Perhaps out of memory?` although the worker's RSS was 19,724 KB.
- **Once headers are sent the 200 stops.** The `/partial` handler's 1,000-byte body read
  151 bytes on a raw socket (200 headers plus 10 body bytes), then EOF.
- **Worker class decides who survives the same request.** With `--threads 2` (gthread) the
  3.0 s request answered 200 in 3,002.0 ms at `--timeout 1`. A C-level regex call holding
  the GIL for 3,817.6 ms froze the main loop: 0 notifies, `WORKER TIMEOUT` at 1,826.6 ms,
  no SIGABRT line, SIGKILL 1,001.8 ms later. A full thread pool queued the next `/ok` and
  logged no timeout.
- **UvicornWorker notifies on a 1,002.9 ms cadence, longer than `--timeout 1`.** 4 of 35
  healthy await requests died across two cells (2 of 5, then 2 of 30 at ten start offsets,
  6.7%); at `--timeout 2` the same request answered 200 in 15 of 15 runs. A blocking
  `time.sleep(3.5)` at `--timeout 2` was timed out in 5 of 5 runs at about 1.8 s, with the
  master's `was sent SIGABRT!` WARNING instead of a traceback.
- **A slow import is not timed out; a broken import halts the master.** A 2,500 ms import
  with `--timeout 1` served its first request at 2,558.2 ms with 0 timeout lines, and
  `--preload` moved the import before `Starting gunicorn` (2,566.1 ms). An `ImportError` at
  import ended the master with exit code 3 after 114.8 ms.
- **`Perhaps out of memory?` is not an OOM finding.** Gunicorn appends it to every worker
  that dies by SIGKILL without reading memory. With no `WORKER TIMEOUT` before the line and
  no OOM record in `dmesg` or `memory.events`, suspect an outside SIGKILL first (a container
  or Kubernetes termination grace period running out, systemd `TimeoutStopSec`, a manual
  `kill -9`) rather than the arbiter's second strike.

## What it measured

The line against the setting, three request lengths, 5 runs each:

| Setting | `WORKER TIMEOUT` after (median, min to max) | Over the setting (median, min to max) | Worker back after the abort (median, min to max) |
|---|---|---|---|
| `--timeout 1` (3.0 s request) | 1,459.0 (1,065.5 to 1,905.6) ms | 459.0 (65.5 to 905.6) ms | 21.9 (20.4 to 24.8) ms |
| `--timeout 2` (5.0 s request) | 2,456.7 (2,011.1 to 2,806.2) ms | 456.7 (11.1 to 806.2) ms | 20.3 (18.2 to 22.5) ms |
| `--timeout 3` (6.0 s request) | 3,411.1 (3,101.3 to 3,891.7) ms | 411.1 (101.3 to 891.7) ms | 20.8 (19.2 to 24.8) ms |

The window is the rule: 1,000 to 2,000 ms at `--timeout 1`. The five runs of each cell
started 0.0, 0.2, 0.4, 0.6 and 0.8 s apart, so each batch samples a different phase of the
arbiter's one-second `wait_for_signals(timeout=1.0)` tick (`arbiter.py` line 417;
`murder_workers()` at line 272). Controls: a 200 ms request answered 200 in about 202 ms and
a 900 ms request in about 902 ms under `--timeout 1`, with no timeout line; a 2.5 s request
under `--timeout 0` answered 200 in about 2.5 s.

Heartbeat evidence (mtime of the unlinked `wgunicorn-*` file read through
`/proc/<pid>/fd/N` every 20 ms; 5 runs per cell, 30 for the UvicornWorker cadence cell):

| Worker and setting | Heartbeat while idle | Heartbeat during the request | Result |
|---|---|---|---|
| sync, `--timeout 1`, idle | 500.7 (500.5 to 500.9) ms | - | no timeout |
| sync, `--timeout 2`, idle | 1,001.2 (1,001.2 to 1,001.3) ms | - | no timeout |
| sync, `--timeout 1`, 3.0 s request | idle period 500.7 ms | 0 notifies; stamp 1,661.1 ms old at the timeout line (1,643.1 to 1,700.7) | `WORKER TIMEOUT`, 500 |
| gthread, `--threads 2`, `--timeout 1`, 3.0 s request | - | 2 notifies, 1,001.2 ms apart (1,000.2 to 1,001.2) | 200 in 3,002.0 ms (3,001.9 to 3,002.2) |
| gthread, `--threads 2`, `--timeout 1`, C call holding the GIL for 3,817.6 ms | - | 0 notifies while the request ran; stamp 1,825.8 ms old at the timeout line (1,815.4 to 1,868.4) | `WORKER TIMEOUT` at 1,826.6 ms, SIGKILL 1,001.8 ms later, no SIGABRT line (0 of 5) |
| gthread, `--threads 2`, `--timeout 1`, two threads busy, one queued | - | the main loop keeps notifying while both threads serve | queued `/ok` 200 in 2,802.8 ms; 0 timeout lines, 0 respawns |
| UvicornWorker, `--timeout 2`, 3.0 s await | - | notify cadence 1,002.9 ms (1,002.4 to 1,003.4) | 200 in 3,001.2 ms |
| UvicornWorker, `--timeout 1`, 3.0 s await | - | cadence 1,002.9 ms is longer than the 1 s timeout; stamp 1,002.8 ms old at the timeout line (1,002.1 to 1,003.4) | 2 of 30 killed, at 301.4 to 2,308.8 ms |
| UvicornWorker, `--timeout 2`, 3.5 s blocking sleep | - | blocked: `time.sleep` never yields to the loop | `WORKER TIMEOUT` at 1,780.2 ms (1,776.2 to 1,827.1), SIGABRT |

The idle notify period is half the timeout because the arbiter passes `self.timeout / 2.0` to
the worker class (`arbiter.py` line 729). `SyncWorker.run_for_one` calls `notify()` before
accept and again inside `wait()` before `select`, so a sync worker inside a request does not
touch the stamp at all: through the 3.0 s request the probe saw one notify at the accept and
none after. gthread's main loop calls `notify()` on every pass; UvicornWorker hands uvicorn
`timeout_notify = self.timeout` and a callback that calls `self.notify()`, and uvicorn's
`on_tick` checks that callback only when its 0.1 s loop counter is a multiple of ten
(`uvicorn/server.py` lines 248, 253 and 266). That is where the 1,002.9 ms cadence comes
from. The 30-run UvicornWorker cell at `--timeout 1` started runs at ten offsets from 0.0 to
0.9 s; both kills fell at the 0.7 s offset, at 301.4 and 2,308.8 ms into the request.

The edge cell: with `--timeout 1` a 1.1 s request is over the setting for 0.1 s of each one
second cycle, so its chance of meeting a tick there is about 10%. Four of five phases
answered 200; the fifth was killed at 1,056.6 ms (shown as 1,057 ms), before the request
finished. The smallest overhead across the fifteen timeout runs was 11 ms past the setting.

## What each ending leaves behind

The same timeout, five different SIGABRT handlers and one deploy signal, 5 runs each:

| What the worker does | Arbiter log lines after `WORKER TIMEOUT` | Exit status | Client sees |
|---|---|---|---|
| Stock sync worker, headers not sent | `Error handling request GET /sleep?ms=3000` and a traceback ending `SystemExit: 1`, then `Worker exiting (pid: N)` | worker traceback: `SystemExit: 1`; worker process exit status: 0 (master prints no exit-code line) | `500 Internal Server Error`, 244 bytes read |
| Stock sync worker, headers already sent | `Error handling request` without a URI, then `Worker exiting (pid: N)` | worker traceback: `SystemExit: 1`; worker process exit status: 0 | 200 headers plus 10 body bytes, then EOF (151 bytes) |
| Sync worker ignores SIGABRT | `Worker (pid: N) was sent SIGKILL! Perhaps out of memory?` 1,001.6 ms later | killed by SIGKILL | connection closed without a response |
| Handler catches SIGABRT, exits 42 | `Worker (pid: N) exited with code 42.` | exit code 42 | connection closed without a response |
| UvicornWorker blocks the event loop | `Worker (pid: N) was sent SIGABRT!` | killed by SIGABRT | connection closed without a response |
| SIGTERM deploy, request outlives `--graceful-timeout 1` | `Handling signal: term` then `Shutting down: Master` at 1,003.3 ms; no SIGKILL line in 0 of 5 runs | master exit 0; worker left as a zombie | connection closed 1,004.1 ms after SIGTERM (1,003.6 to 1,004.6) |

The stock handler is `handle_abort` in `gunicorn/workers/base.py`: it sets `self.alive =
False`, calls the `worker_abort` hook and calls `sys.exit(1)` (lines 197 to 200). The request
handler catches `SystemExit` (`gunicorn/workers/sync.py` line 200), so the worker process leaves
with exit status 0 even though its traceback says `SystemExit: 1`; the master prints no
`exited with code` line, and `handle_error` writes the 500 when the headers are still unsent.
UvicornWorker's `init_signals` resets gunicorn's handlers to
`SIG_DFL` for every signal it lists except SIGUSR1, so SIGABRT kills the process and the
master logs the WARNING. The custom handler wrote signum 6 to a file in all five runs and
called `os._exit(42)`; the master logged the exit code about 2 ms after the timeout line.

## Lines that are not a WORKER TIMEOUT

| Log line | What it means | Check next |
|---|---|---|
| `[CRITICAL] WORKER TIMEOUT (pid:N)` | The heartbeat stamp is older than the timeout at an arbiter tick; SIGABRT is sent | the lines right after it, which name the ending |
| `[WARNING] Worker (pid:N) was sent SIGABRT!` | The worker died by SIGABRT itself: UvicornWorker resets gunicorn's handler | a blocking call in the event loop |
| `[ERROR] Worker (pid:N) was sent SIGKILL! Perhaps out of memory?` | The arbiter's second strike after an ignored SIGABRT, or a worker killed at the `--graceful-timeout` deadline; the line never reads memory | is there a `WORKER TIMEOUT` directly before it? |
| `[ERROR] Worker (pid:N) exited with code N.` | The worker process ended with that status; code 3 halts the master | code 3 leads to the next line |
| `[ERROR] Reason: Worker failed to boot.` | An exception during worker startup; the timer never fired | the traceback above it and the import it names |

`Worker (pid:N) exited with code 3.` is `WORKER_BOOT_ERROR = 3` (`arbiter.py` line 33) and
the master raises `HaltServer` (line 683). `Worker failed to boot.` means the module imported
but the worker raised before it was ready, while `App failed to load.` is the same halt for
gunicorn's own `AppImportError`.

The SIGKILL line comes from `reap_workers`: when `waitpid` reports a signal death, gunicorn
formats `Worker (pid:%s) was sent %s!` and appends ` Perhaps out of memory?` only for SIGKILL
(lines 663 and 668). It never reads `/proc`, a cgroup counter or the OOM killer's log before
printing it. With no `WORKER TIMEOUT` before the line and no OOM kill in `dmesg -T | grep -i
-E 'oom|killed process'` (or `journalctl -k`) and in `/sys/fs/cgroup/memory.events`
(`oom_kill`; cgroup v1 keeps the counter in `memory.oom_control`), the arbiter's second
strike is ruled out, because that strike always follows a `WORKER TIMEOUT` and an ignored
SIGABRT. Suspect an outside SIGKILL first: a container runtime or Kubernetes termination
grace period running out, systemd `TimeoutStopSec` expiring, or a manual `kill -9`. The shell
code 137 (128 + 9) fits every SIGKILL sender, so it separates nothing.

On SIGTERM the master waits up to `graceful_timeout` (deadline at `arbiter.py` line 460)
and calls `kill_workers(signal.SIGKILL)` at line 489. Line 493 makes one final
`reap_workers()` pass before the master halts, and the `was sent SIGKILL` line is written
only by that pass (lines 663 to 669). The signal is asynchronous, so a single
`waitpid(WNOHANG)` right after `os.kill` can find nothing to reap; the worker stayed a
zombie in 5 of 5 runs and the line was logged in 0 of them.

## Startup

| Startup | Import | `WORKER TIMEOUT` lines | Serving after |
|---|---|---|---|
| Slow import (2,500 ms), no preload, `--timeout 1` | in the worker | 0 | 2,558.2 ms (2,557.1 to 2,561.7) |
| Slow import (2,500 ms), `--preload`, `--timeout 1` | in the master before `Starting gunicorn` | 0 | 2,566.1 ms (2,561.7 to 2,569.0) |
| `ImportError` at import, `--timeout 1` | raises at import | 0; master exit 3 after 114.8 ms (114.5 to 214.4) | never |

The fresh heartbeat file carries a wall-clock mtime until the booted worker's first
`notify()`: `tempfile.mkstemp` stamps it in `spawn_worker` before the fork (`arbiter.py`
line 729, `workertmp.py` line 23). During the 2.5 s import the probe measured `mtime -
time.monotonic() = 1,797,670,296` s, the host's wall-minus-monotonic offset (recorded in
`results/01_host.json`). In the arbiter's comparison (`time.monotonic() - last_update() <=
self.timeout`, line 612) that is a negative age, so a booting worker cannot be timed out in
this version. That is two clocks meeting in one comparison, not a documented feature: do not
plan a slow import around it. `--preload` is the supported way to keep imports out of the
workers.

## Classify your own log

`sandbox/workerwatch.py` has three entry points:

- `parse(lines)` (and `parse_line(index, line)`) turns each gunicorn log line into an
  `Event(index, ts, pid, level, msg, kind, worker, detail)` and drops traceback lines. Kinds:
  `timeout`, `boot`, `signal`, `exit_code`, `exiting`, `boot_failure`, `shutdown`, `other`.
- `stories(events)` groups events by worker pid into `Story(pid, boot, timeout, aftermath,
  outcome)`. Outcomes: `timeout_clean_exit` (stock sync worker: `Worker exiting (pid: N)` with
  no signal line), `timeout_sigabrt` (UvicornWorker's `was sent SIGABRT!`),
  `timeout_sigkill` (an ignored SIGABRT, SIGKILL one tick later), `timeout_exit_code`,
  `timeout_unresolved`, `boot_failure`, `sigkill_shutdown` (SIGKILL with no timeout before
  it), `exited`, `clean_exit`, `running`. `counts(items)` tallies them.
- `audit_settings(timeout=, graceful_timeout=, worker_class=, longest_request_s=,
  longest_block_s=)` returns `Finding(code, message)` for `timeout_disabled`,
  `request_exceeds_timeout` (sync, `longest_request_s >= timeout`), `uvicorn_cadence`
  (UvicornWorker at `timeout <= 1`), `blocking_exceeds_timeout` (UvicornWorker or gthread,
  `longest_block_s >= timeout`) and `graceful_below_request` (`graceful_timeout <
  longest_request_s`). The thresholds are the medians measured here.

```
$ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import workerwatch as ww
lines = [
    '[2026-12-19 21:11:24 +0900] [69] [CRITICAL] WORKER TIMEOUT (pid:71)',
    '[2026-12-19 21:11:24 +0900] [71] [INFO] Worker exiting (pid: 71)',
    '[2026-12-19 21:11:24 +0900] [73] [INFO] Booting worker with pid: 73',
]
print([(s.pid, s.outcome) for s in ww.stories(ww.parse(lines))])
print([f.code for f in ww.audit_settings(timeout=1, graceful_timeout=1,
      worker_class='sync', longest_request_s=3.0)])"
[(71, 'timeout_clean_exit'), (73, 'running')]
['request_exceeds_timeout', 'graceful_below_request']
```

The tests feed it the recorded log shapes plus three live servers: a sync timeout and
respawn, gthread answering the same request, and an ignored SIGABRT ending in the SIGKILL
line.

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    58 passed

The tests read every recorded JSON under `results/`, check the classification and the
settings audit, run three live gunicorn servers on loopback, and verify every quotation
against `sources/`. Each probe starts its own gunicorn master on 127.0.0.1 with a free port,
sends one request per run and stops the process tree on exit; nothing connects to a server
already running. A probe timestamps each line as it arrives on the pipe with
`time.monotonic()`. The probes write their JSON back into `results/`.

    python3 probes/02_timeout.py         # 7 cells x 5 runs: inside, at the edge of and over --timeout 1/2/3, and --timeout 0
    python3 probes/03_heartbeat.py       # 5 cells x 5 runs: idle and busy notify cadence read from /proc/<pid>/fd
    python3 probes/04_signals.py         # 3 cells x 5 runs: stock SIGABRT, ignored SIGABRT, a handler that exits 42
    python3 probes/05_extra.py           # 9 cells x 5 runs: client views, gthread / UvicornWorker, slow boot, preload, boot crash, SIGTERM shutdown
    python3 probes/07_uvicorn_cadence.py # 30 runs at --timeout 1 across ten start offsets, 10 at --timeout 2
    python3 probes/08_gthread_limits.py  # 2 cells x 5 runs: a GIL-holding regex call on gthread, a full thread pool, 3 calibration calls
    python3 probes/01_host.py            # host, package versions and gunicorn defaults
    python3 probes/06_sources.py         # verify the quotations against sources/

## What it cannot tell you

- One gunicorn version (27.0.1), one uvicorn (0.54.0), one Python (3.12.16), Linux
  6.12.118-guest-1.2 x86_64, 4 CPUs, loopback, one worker per server. Not measured: gevent
  workers, the built-in `asgi` worker (Gunicorn 24 and later), the `uvicorn-worker` 0.4.0
  package (the file comparison puts the same class there apart from the licence header and
  a DeprecationWarning), TLS, a proxy, network latency, more than one worker,
  `SO_REUSEPORT`, containers and other gunicorn versions.
- Gunicorn's own log timestamps have one-second resolution; every timing here is the
  probe's `time.monotonic()` as it reads the piped output.
- The detection overhead follows the arbiter's one-second tick, so five runs per cell sample
  five phases of that tick, not its distribution. The 30-run UvicornWorker cell samples ten
  start offsets (three runs each) and still sees a phase coincidence, not a population
  probability.
- The slow-boot result rests on a two-clock comparison in Gunicorn 27.0.1 (`workertmp.py`
  line 23, `arbiter.py` line 612), not on a documented guarantee.
- The graceful-timeout explanation for the missing SIGKILL line is a reading of `arbiter.py`
  lines 489, 493 and 663 to 669, confirmed by 5 runs, not a deterministic rule.

`sources/` holds the Gunicorn 27.0.1 and uvicorn 0.54.0 source files the quotations come from
(MIT and BSD licensed, copied unmodified), the gunicorn.org settings and ASGI pages, the
uvicorn deployment guide, the gunicorn release notes and the uvicorn-worker 0.4.0 worker
file the packaging note was compared against.

The article's download has the same JSON with the probes, tests, sources and recorded text:
<https://techbobby.com/wp-content/uploads/2026/12/worker-timeout-records.zip>.

Article: <https://techbobby.com/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/>
