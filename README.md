# techbobby-playbooks

[![tests](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml/badge.svg)](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml)

Reproducible Python playbooks for HTTP and PostgreSQL failures — measured on loopback, recorded, tested.

Four playbooks, 198 tests. Each directory is the code behind one write-up at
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

Recorded with: CPython 3.12.16, glibc 2.41, Linux 6.12.118 (6.12.118-guest-1.2 for the WebSocket and
PostgreSQL runs), 4 vCPUs, loopback TCP, and the library versions each playbook's `playbook.yaml`
lists — requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0, aiohttp 3.14.5, websockets 17.4,
PostgreSQL 16.2 with asyncpg 0.32.0.

## What the tests check

The tests verify the record, not the libraries. `pytest` replays every recorded ending through the
shipped module — the JSON under `results/` where a playbook ships one, the ending table and the proxy
where the record is the code — and fails when a verdict and its record disagree. It does not call requests, httpx, aiohttp, websockets, asyncpg or nginx again, so a new library release
is invisible to CI until a probe is rerun. Nothing here is a benchmark, and every figure was produced
on that one loopback host; no number is quoted from a vendor's documentation.

The nginx playbook is a Python reverse proxy that runs the nginx 1.27.3 decision table over real
sockets; no nginx binary was measured, and its README says so before the first table.

## Roadmap (4 / 10)

The four that are done, each with tests and a record:

- [x] nginx `499` vs `408` — which side ended the connection
- [x] `IncompleteRead` vs `ChunkedEncodingError` — four names for one cut body
- [x] WebSocket close code `1006` — the endings that are not a close frame
- [x] PostgreSQL `53300` — the last slot and the queue

The next six, in the order the write-ups are going:

- [ ] Linux `ECONNRESET`, `EPIPE` and `ETIMEDOUT` on a socket write: three endings, one `OSError` family
- [ ] TLS `close_notify` vs a `bad record mac` alert: which layer saw the end
- [ ] `asyncio.TimeoutError` vs `CancelledError`: whether the call that moved money ran
- [ ] `EMFILE` (too many open files) and where the count actually was
- [ ] PgBouncer `server conn crashed?` vs a plain `53300`
- [ ] HTTP/2 `RST_STREAM` codes in front of a `499`

Watch or star the repository to get them as they land; each one arrives with its probes, its JSON and
its tests in the same commit.

## Running the tests

    for p in playbooks/http/nginx-499-vs-408-which-side-ended-the-connection \
             playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body \
             playbooks/http/websocket-close-code-1006-endings-not-a-close-frame \
             playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue
    do
        (cd "$p" && python3 -m pytest tests -q) || exit 1
    done

`.github/workflows/tests.yml` runs that test run for each playbook in a matrix on every push and
pull request, on Python 3.12, installing that playbook's `requirements.txt` first where it has one.
A single playbook is the same line from its own directory:

    cd playbooks/http/nginx-499-vs-408-which-side-ended-the-connection
    python3 -m pytest tests -q

The truncation and websocket playbooks install their own `requirements.txt` first, because their tests
drive requests, urllib3, httpx, aiohttp, websockets and h11. A playbook that opens sockets binds
loopback ports and is meant for a throwaway machine. The PostgreSQL playbook's tests need no
database; its probes start a private PostgreSQL 16.2 cluster from `$PG_BIN`, from `pg_ctl` on `PATH`,
or from the `pgserver` wheel.

## Layout

    playbooks/<category>/<slug>/
        README.md       the short answer, what it measured, how to run it, what it cannot tell you
        playbook.yaml   slug, category, article URL, date, test count
        sandbox/        the module under test
        probes/         the measurement scripts, one JSON per probe
        results/        the recorded output, where a test reads it
        tests/          pytest
        sources/        the quoted lines, with the script that fetches them

Categories: `http`, `data`.

## Corrections

If a reproduction does not fail the way its notes say, open an issue with your kernel and Python
version. A playbook that stopped reproducing is a bug in the playbook, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE).
