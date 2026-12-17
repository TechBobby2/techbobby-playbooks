# techbobby-playbooks

[![tests](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml/badge.svg)](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml)

Reproducible playbooks for HTTP, PostgreSQL and Linux process endings — measured on loopback or on one host, recorded, tested.

Five playbooks, 241 replay tests. Each directory is the code behind one write-up at
[techbobby.com](https://techbobby.com): the smallest reproduction, the recorded output, a classifier
you can import into your own handler, and the tests that keep the numbers from drifting.

## Find your error

| You see | What actually happened | Do this | Playbook |
|---|---|---|---|
| nginx logs `499` | The request was complete and nginx was working on it (or writing the response) when the client left. If no byte of the response had gone out, 499 is the access line; once one had, the line keeps the response's status and only `$body_bytes_sent` stops short. | A `499` with `urt` of a second or more is a client that gave up waiting: shorten the wait before the first byte, or raise the client's timeout. | [nginx-499-vs-408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) |
| nginx logs `408` | A timer fired between two reads: the head, the body, or `send_timeout` while a client stopped reading (1,001 ms on a 1.0 s timer, 5/5 runs). | Raise `client_header_timeout` or `client_body_timeout` for that route; if `urt` is above 0 the client stopped reading, so look at `send_timeout` and the body size instead. | [nginx-499-vs-408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) |
| nginx logs `400` with `$body_bytes_sent` 0 | The head or body never finished. There was no complete request for nginx to abandon, so this is not a 499 and not a timeout. | Nothing to tune: the request never arrived complete. | [nginx-499-vs-408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) |
| `IncompleteRead`, `ChunkedEncodingError`, `RemoteProtocolError` or `ClientPayloadError` while reading a body | The body ended early. The class names the layer that noticed, not the event: a length cut, a reset, a stall and a broken chunk frame each move the name, and requests raises the chunked name for a `Content-Length` body too. | Retry only when the method is repeatable (`GET`, `HEAD`, `OPTIONS`, `TRACE`, `PUT`, `DELETE`) or a key the server honours is in hand: a `POST` may already have run. | [incompleteread-vs-chunkedencodingerror](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) |
| `response.read(64)` returns a short body and raises nothing | `http.client` hands back what it read when the declared length is short, a compatibility branch in CPython, so no version bump changes it. | Compare `response.length` with `Content-Length`, or read the declared length. | [incompleteread-vs-chunkedencodingerror](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) |
| `1006` with a sent code of `1002` or `1007` | Your side refused the peer's close frame: a reason that is not UTF-8, a one-byte payload, or a frame carrying 1005. The peer is not a flaky network. | Do not reconnect on a backoff; the same bytes fail again. Fix the frame. | [websocket-1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) |
| `1006` with no close frame sent | The transport vanished: a FIN with no close frame, a reset, a truncated frame or an expired keepalive. Whether the last message arrived is unknown. | Reconnect is fine; treat the last message as unsent and make the handler idempotent. | [websocket-1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) |
| `53300` with `remaining connection slots are reserved for roles with the SUPERUSER attribute` | A reserved slot refused the role, not `max_connections`: with `superuser_reserved_connections=3`, the application role got 21 of 24 slots and the superuser 3. | A bigger pool keeps failing at the same count: raise the slots the role can reach, or keep the pool under them. | [postgresql-53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) |
| `53300` with `sorry, too many clients already` | The hard wall: the superuser reserve was in use as well, which is the last text anyone gets. | Cut idle backends or add slots; the reserve is already spent, so a permission change buys nothing here. | [postgresql-53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) |
| `TimeoutError` with an empty message from a pool call | Two endings look identical: the pool queue (nothing reached a backend) and a query the client cancelled (the server had it). Only the stage the call was in separates them. | Keep the stage in the log line: `acquire` is a requeue with the pool healthy, `query` is a reusable connection with an unknown outcome. | [postgresql-53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) |
| `57014` or `55P03` inside a transaction | The server aborted the statement. `statement_timeout` and `lock_timeout` both leave a failed transaction behind, and every later statement meets `25P02` until a rollback. | `ROLLBACK` before reusing the connection. The client-side command timeout in the same playbook is the other case: that connection stays usable. | [postgresql-53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) |
| exit status `137` with no other trace | A shell writes 128+9 for a kill, and a program that calls `exit(137)` writes the same 137. Python keeps `-9` and `+137` apart, the raw wait status keeps `9` and `35,072` apart, and `os.system()` returns the shell code shifted left eight bits because `/bin/sh` forked and waited. | Read the returncode or the raw wait status before naming a signal; a shell code alone names none. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `-9` with a flat cgroup `memory.events` `oom_kill` | The SIGKILL came from a manual kill, an eviction, or an OOM outside this cgroup. The status cannot name the sender; a counter that did not move rules the cgroup OOM killer out. | Record the returncode, the cgroup path and `memory.events` before and after; a rise in `oom_kill` names the killer, a flat counter sends you to whoever sent the signal. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `139` from a crash, and no core file | SIGSEGV ended the process; whether a core is written depends on `RLIMIT_CORE` and the core pattern, so a core-dumping signal guarantees nothing. | Turn on `faulthandler` for the faulting line and thread, and read `RLIMIT_CORE` before hunting a core file. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `143` in the log although the SIGTERM handler calls `sys.exit(0)` | The handler never decided the status: the default disposition ran. A handler that calls `sys.exit(143)` leaves an ordinary exit that the shell also prints as 143, so the shell code cannot tell them apart. | Log one line from inside the handler and exit with a status you chose; keep the Python returncode beside the shell code. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `124` from a step whose command should have said `143` or `137` | GNU `timeout` replaced the command's ending with its own 124; `-s KILL` returns 137 through a shell but -9 to a parent that spawns timeout itself. | Add `--preserve-status` when the command's own ending matters, and `--kill-after` for a child that ignores TERM. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |

Each playbook README repeats the short answer for its own error strings, then the table the figure
came from and the module call that reproduces it.

## What a measurement looks like

One matrix from this repo, the truncation playbook: a 1,000-byte body that stops at 400, four
readers, the same cut, reset and stall on a loopback socket.

| Ending | `http.client` | requests | httpx | aiohttp |
|---|---|---|---|---|
| Content-Length cut, FIN | `IncompleteRead`, 400 bytes on the exception | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Content-Length cut, reset | `ConnectionResetError` | `ChunkedEncodingError` | `ReadError` | `ClientPayloadError` |
| Body stalls, no close | `TimeoutError` | `ConnectionError` | `ReadTimeout` | `TimeoutError` |
| No terminal chunk | `IncompleteRead`, 300 bytes in `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Bad chunk-size line | `IncompleteRead`, empty `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientResponseError` |

630 recorded calls, five runs per cell, in `results/02_matrix.json` of that playbook. Five endings,
ten distinct exception classes: a handler that switches on one class catches one of the five.

Recorded with: CPython 3.12.16, glibc 2.41, Linux 6.12.118 (6.12.118-guest-1.2 for the WebSocket,
PostgreSQL and signal runs), 4 vCPUs, loopback TCP, and the library versions each playbook's
`playbook.yaml` lists — requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0, aiohttp 3.14.5,
websockets 17.4, PostgreSQL 16.2 with asyncpg 0.32.0, /bin/dash with bash 5.2.37 and coreutils
timeout 9.7.

## What the tests check

The tests verify the record, not the libraries. `pytest` replays every recorded ending through the
shipped module — the JSON under `results/` where a playbook ships one, the ending table and the proxy
where the record is the code — and fails when a verdict and its record disagree. It does not call requests, httpx, aiohttp, websockets, asyncpg or nginx again, so a new library release
is invisible to CI until a probe is rerun. Nothing here is a benchmark, and every figure was produced
on one host; the Linux playbook is the only one that also quotes vendor documentation, and each of
its quotations sits in a blockquote with its source.

The nginx playbook is a Python reverse proxy that runs the nginx 1.27.3 decision table over real
sockets; no nginx binary was measured, and its README says so before the first table.

## Roadmap

Done, each with tests and a record:

- [x] nginx `499` vs `408` — which side ended the connection
- [x] `IncompleteRead` vs `ChunkedEncodingError` — four names for one cut body
- [x] WebSocket close code `1006` — the endings that are not a close frame
- [x] PostgreSQL `53300` — the last slot and the queue
- [x] Linux `137` / `139` / `143` — the kernel's signal against the shell's `128+n`

Next: Linux `ECONNRESET` / `EPIPE` / `ETIMEDOUT` on a socket write, TLS `close_notify` vs a
`bad record mac` alert, and `asyncio.TimeoutError` vs `CancelledError`. Each one lands with its
probes, its JSON and its tests in the same commit.

## Running the tests

    for p in playbooks/http/nginx-499-vs-408-which-side-ended-the-connection \
             playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body \
             playbooks/http/websocket-close-code-1006-endings-not-a-close-frame \
             playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue \
             playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n
    do
        (cd "$p" && python3 -m pytest tests -q) || exit 1
    done

`.github/workflows/tests.yml` runs that test run for each playbook in a matrix on every push and
pull request, on Python 3.12, installing that playbook's `requirements.txt` first where it has one.
The matrix lists the HTTP and the PostgreSQL playbooks; the Linux playbook until it joins the matrix
is the same line from its own directory:

    cd playbooks/http/nginx-499-vs-408-which-side-ended-the-connection
    python3 -m pytest tests -q

The truncation and websocket playbooks install their own `requirements.txt` first, because their tests
drive requests, urllib3, httpx, aiohttp, websockets and h11. A playbook that opens sockets binds
loopback ports and is meant for a throwaway machine. The PostgreSQL playbook's tests need no
database; its probes start a private PostgreSQL 16.2 cluster from `$PG_BIN`, from `pg_ctl` on `PATH`,
or from the `pgserver` wheel. The Linux playbook needs nothing beyond pytest: its tests replay the
recorded endings, check the shell-code arithmetic and verify every quoted manual line against the
downloaded file in `sources/`.

## Layout

    playbooks/<category>/<slug>/
        README.md       the short answer, what it measured, how to run it, what it cannot tell you
        playbook.yaml   slug, category, article URL, date, test count
        sandbox/        the module under test
        probes/         the measurement scripts, one JSON per probe
        results/        the recorded output, where a test reads it
        tests/          pytest
        sources/        the quoted lines, with the script that fetches them

Categories: `http`, `data`, `linux`.

## Corrections

If a reproduction does not fail the way its notes say, open an issue with your kernel and Python
version. A playbook that stopped reproducing is a bug in the playbook, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE).
