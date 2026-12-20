# techbobby-playbooks

[![tests](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml/badge.svg)](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml) (CI: 4/12 playbooks; remaining 8 run locally via ./run_all.sh)

Twelve reproductions of operational errors. Each playbook has a probe that records its
output as JSON, a small classifier in `sandbox/` to copy into your own handler, and pytest checks
that compare the record with the verdict.

- Measured on one host (4 vCPUs; loopback sockets where a playbook uses them, fresh child
  interpreters for the asyncio task exception playbook); no proxies, load balancers, or real
  networks are in these numbers, and nothing here is a benchmark.
- The nginx playbook is a Python model of the nginx 1.27.3 decision table; no nginx binary was
  measured.
- Most tests replay recorded JSON and tables, so a new library release stays invisible until its
  probe is rerun. A few live loopback tests use the pinned versions listed below.

## Quickstart

    git clone https://github.com/TechBobby2/techbobby-playbooks.git && cd techbobby-playbooks
    python3 -m pip install pytest
    python3 -m pytest playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/tests -q

That runs the Linux exit-code playbook in a few seconds with only pytest installed. `./run_all.sh`
runs all twelve playbooks.

## Find your error

Measured on 127.0.0.1; proxies, load balancers and real networks are not in these numbers. Each
playbook README has the full short answer, the measurement table it came from, and the module call
that reproduces it. Figures are 5 runs per cell unless noted (the asyncio task exception playbook
uses 35, the curl exit code playbook 7), loopback where sockets are used, single host, rounded here; the READMEs keep the
recorded precision.

| You see | What happened | Do this | Playbook |
|---|---|---|---|
| `IncompleteRead`, `ChunkedEncodingError`, `RemoteProtocolError`, `ClientPayloadError`, or a short body with no exception | A response body ended early. The exception name comes from the client library and the ending: a cut `Content-Length`, reset, stall, or broken chunk frame each move it. requests raises `ChunkedEncodingError` even for a `Content-Length` body, and `http.client`'s `read(64)` can return a short body without raising. | Retry idempotent methods (`GET`, `HEAD`, `OPTIONS`, `TRACE`, `PUT`, `DELETE`); retry `POST` or `PATCH` only with an idempotency key the server honours. Compare `response.length` with `Content-Length`. | [incompleteread-vs-chunkedencodingerror](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) |
| WebSocket close code `1006`, with sent `1002`/`1007`/`1011` or no close frame | `1006` means no close frame was received. A sent `1002` or `1007` means your side refused the peer's close frame (invalid reason, one-byte payload, or code 1005), and the same bytes fail again. A sent `1011` or no close frame means the transport or keepalive ended, so delivery of the last message is unknown. | Fix refused frames instead of reconnecting on a backoff. For a lost transport, reconnect, mark the last message unsent, and make the handler idempotent. | [websocket-1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) |
| `53300` with `remaining connection slots are reserved for roles with the SUPERUSER attribute` or `sorry, too many clients already`, or an empty `TimeoutError` from a pool call | The reserved-slot message means the role hit `superuser_reserved_connections` (the application role got 21 of 24 slots with a reserve of 3). The second is the hard wall after the reserve is spent. An empty `TimeoutError` is either the pool queue at `acquire` (no backend touched) or a client-cancelled query at `query` (the server had it). `57014` and `55P03` inside a transaction leave it aborted (`25P02`) until `ROLLBACK`. | Size the pool to the slots the role can reach. Keep the stage (`connect`, `acquire`, `query`) in the log line next to the exception class. `ROLLBACK` before reusing a connection after any server-side timeout. | [postgresql-53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) |
| `ERROR: deadlock detected` (`40P01`), a deadlock reported about a second after the cycle, or look-alikes `55P03`, `40001`, `25P02` | PostgreSQL runs the check when a blocked backend's `deadlock_timeout` fires (1 s default; a 50 ms setting aborted at about 51 ms, 200 ms at about 201 ms), and the first waiter whose check fires is usually the victim. `lock_timeout` (`55P03`), `NOWAIT`, `statement_timeout` (`57014`), and `40001` in REPEATABLE READ are separate endings. Every lock error aborts the transaction until `ROLLBACK`, and a savepoint keeps the locks taken before it. | `ROLLBACK` and rerun the whole transaction with backoff. Taking locks in one order prevents the cycle. Do not try to retry in place inside a savepoint. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| Exit status `137`, `139`, `143`, `124`, or Python returncode `-9` | Shells print `128 + signal`; `Popen.returncode` keeps `-9` for SIGKILL and `+137` for `exit(137)`, and the raw wait status keeps `9` and `35,072` apart. A SIGTERM handler calling `sys.exit(0)` erases the 143. A missing core for `139` depends on `RLIMIT_CORE`. GNU `timeout` returns its own `124` whenever the deadline fires. | Read the Python returncode or raw wait status before naming a signal. Check the cgroup `memory.events` `oom_kill` delta before naming an OOM killer. Enable `faulthandler` and read `RLIMIT_CORE` for `139`; use `--preserve-status` and `--kill-after` where needed. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `'utf-8' codec can't decode byte 0x89 in position 0: invalid start byte`, `illegal multibyte sequence`, `unexpected end of data`/`truncated data`, mojibake, a buffer-relative `start` offset, or `ascii` from the environment | `0x89` at position 0 is the first byte of the PNG signature, so the usual cause of that exact message is opening a PNG or other binary file as text; check the file signature first. For text, `invalid start byte` and `illegal multibyte sequence` mean the declared codec and the writer's encoding differ (euc-kr refuses `8c63b9e6` that cp949 reads as `똠방`), while `unexpected end of data` and `truncated data` mean the payload was cut. cp1252 accepted 15 of 16 payloads and invented characters. A text stream's `start` offset is inside one 8,192-byte buffer, and an `ascii` codec often comes from the environment. | Check for binary magic bytes first. Run `try_codecs()`/`choose()` and name a codec only when exactly one candidate accepts the bytes. Use `line_of()` on bytes for line numbers. Name `encoding=` at every call and test with `-X warn_default_encoding -W error::EncodingWarning`. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| `OOM command not allowed when used memory > 'maxmemory'`, writes failing while some reads answer, a thrashing cache, a replica above its `maxmemory`, or a kill below the ceiling | The ceiling was reached and the policy found no key it may evict. With no TTL keys, `noeviction` and all four `volatile-*` policies accepted 6,971 writes and refused the next; the three `allkeys-*` policies accepted all 15,000 and evicted 8,029. Commands with `denyoom` are refused even when read-only (`SORT` without `STORE`). `maxmemory` compares against `used_memory` (dataset plus about 88 bytes per key), and replicas ignore their own ceiling by default. The ceiling is checked between commands, so one large command can overshoot and be killed. | Read `maxmemory_policy` and the TTL count in `INFO` before adding memory. Free keys with `DEL`/`UNLINK` or raise the ceiling with `CONFIG SET maxmemory`; compare `evicted_keys` with `keyspace_hits`. Remove `maxmemory` from replicas or keep it above the master's dataset, and leave headroom for the largest command. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| `SSLV3_ALERT_HANDSHAKE_FAILURE` (alert 40), `TLSV13_ALERT_CERTIFICATE_REQUIRED`/`TLSV1_ALERT_UNKNOWN_CA` on the first read, `CERTIFICATE_VERIFY_FAILED` (verify code 62), `TLSV1_ALERT_PROTOCOL_VERSION` (70), `TLSV1_UNRECOGNIZED_NAME` (112), or an empty stream/`WRONG_VERSION_NUMBER` | Alert 40 has five causes: a TLS 1.2 cipher list, a TLS 1.3 ciphersuite list, a TLS 1.3 signature algorithm, a missing TLS 1.2 client certificate, or an SNI callback. Only the server's error string separates them. Under TLS 1.3 client-cert alerts (116 and 48) arrive encrypted on the first read after `connect()`. A hostname mismatch makes the client send alert 42 while the server sends none. A version gap answers 70, an SNI rejection answers 112 in plaintext, and an ALPN mismatch, plain HTTP to a TLS port, or TLS on a plain HTTP port produce no alert from the server. | Read the server's own error string (`no shared cipher`, `no suitable signature algorithm`, `peer did not return a certificate`). Treat a first-read failure as a certificate rejection. Fix certificate names or SNI for alert 42, align version ranges, and check the port and negotiated ALPN. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `WORKER TIMEOUT`, a 244-byte 500 or a 200 cut at 151 bytes on a timed-out request, `Worker (pid:N) was sent SIGKILL! Perhaps out of memory?`, a request that passes under gthread or UvicornWorker, or `Worker failed to boot.` | The arbiter checks the sync worker's heartbeat file at a 1 s tick, so the timeout lands between the setting and 1 s later (1,000 to 2,000 ms at `--timeout 1`, median 1,459 ms), and the heartbeat is touched only between requests. The stock sync worker's abort prints a `SystemExit: 1` traceback, but the request handler catches `SystemExit`, so the worker process exits with status 0 and the master logs no exit-code line; headers unsent give the 244-byte 500, headers sent cut the 200 at 151 bytes. An ignored SIGABRT is followed by SIGKILL one tick later, and the `Perhaps out of memory?` line does not read memory. gthread notifies from threads; UvicornWorker's cadence is 1,003 ms, longer than `--timeout 1` (4 of 35 healthy awaits killed; `--timeout 2` answered 200 in 15 of 15). Blocking calls and GIL-holding C calls stop the heartbeat. A slow import is not timed out; a broken import exits the master with code 3. | Set `--timeout` well above the longest request. Use gthread for blocking I/O, and keep UvicornWorker's timeout several seconds above its one-second cadence. Move blocking and GIL-holding work off the loop, use `--preload` for slow imports, and treat `Worker failed to boot.` as exit code 3. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| `Task exception was never retrieved`, `_GatheringFuture exception was never retrieved`, a warning arriving seconds later or after the program ends, or one silenced after `task.cancel()` | The Future finalizer writes the warning when the last reference to a failed Task is dropped, not when it raises: dropped at once, the handler ran 0.030 to 0.058 ms after the raise; held in a list for 50 ms, it warned at 50.2 to 50.3 ms. Reading the outcome once (`await task`, `task.exception()`, `task.result()` or a reading done callback) clears the same log flag; `cancel()` on a finished task also clears it before the pending check and returns `false`. A discarded `gather()` reads its children and leaves the warning on the returned `_GatheringFuture`; an outer `shield()` cancel removes the inner reader. A pending task in a self-made cycle warns only at `gc.collect()` (1.7 to 3.3 ms after it), and eager tasks created through `asyncio.create_task()` wait for the collector (1.414 to 2.125 ms after it). | Keep the task and read it once in a done callback (`TaskKeeper` in `sandbox/taskguard.py`), or await the result; do not treat `cancel()` as a read. Log the task name before the reference is dropped, and match the suffix `exception was never retrieved` rather than the word `Task`. | [asyncio-task-exception](playbooks/python/task-exception-was-never-retrieved-who-retrieves-the-asyncio-failure/) |
| nginx logs `499`, `408`, or `400` with `$body_bytes_sent` 0 (Python model, not nginx binary) | A Python reverse proxy applies the nginx 1.27.3 decision table over loopback sockets; no nginx binary was measured. `499` is logged when the request was complete and the client left before any response byte went out; once a byte went out, the line keeps the response's status and only `$body_bytes_sent` stops short. `408` is a timer between reads (`client_header_timeout`, `client_body_timeout`, or `send_timeout` while a client stopped reading). `400` means the head or body never finished. | `rt` is `$request_time` and `urt` is `$upstream_response_time`. A `499` with `urt` of a second or more is a client that gave up waiting: shorten the time to first byte or raise the client's timeout. If `urt` is above 0 on a `408`, the client stopped reading: check `send_timeout` and the body size. A `400` leaves nothing to tune. | [nginx-499-vs-408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) |
| curl exit `7`, `35`, `52`, `56` (or `18`, `60`, `58`), or `Empty reply from server` / `Recv failure: Connection reset by peer` | On curl 8.14.1 the code names the layer where the transfer stopped: `7` nothing accepted the TCP connection (closed port, refused proxy, missing `--unix-socket`; DNS is `6`, connect timeout `28`), `35` TCP is up and the TLS handshake did not finish (wrong version number, close after the ClientHello, version or cipher alert, TLS 1.2 client certificate), `52` the request went out and a FIN brought nothing parseable back, `56` the socket reported a receive error (reset at any stage, or a TLS 1.3 `certificate_required` alert after the handshake), `18` a short body after a parsed status line, `60` certificate verification, `58` a local certificate or key file. | Branch on the exit code and log the first stderr line. Retry only the transient codes (`7`, `18`, `28`, `35`, `52`, `56`): `--retry` retries only `28`, `--retry-connrefused` adds `7`, `--retry-all-errors` adds the rest but also retries the permanent `22`, `58` and `60`, so stop after the first attempt on those (`curlguard.retry_plan`). | [curl-exit-codes](playbooks/http/curl-exit-code-7-52-56-35-which-layer-ended-the-request/) |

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

## Recorded with

All figures were produced on one host over loopback TCP with 4 vCPUs. Each version below was
checked against the installed binary or package on the measurement host and against its upstream
release data; the pins live in each playbook's `playbook.yaml` and `requirements.txt`.

| Component | Version | Playbook |
|---|---|---|
| CPython | 3.12.16 | all |
| glibc | 2.41 | all |
| Linux kernel | 6.12.118 (`6.12.118-guest-1.2` for the WebSocket, PostgreSQL, Linux, UnicodeDecodeError, Gunicorn, asyncio task exception, Redis, curl and TLS runs) | all |
| pytest | 8.3.4 | all |
| requests | 2.34.2 | HTTP truncation |
| urllib3 | 2.8.0 | HTTP truncation |
| httpx | 0.28.1 | HTTP truncation |
| h11 | 0.16.0 | HTTP truncation, WebSocket |
| aiohttp | 3.14.5 | HTTP truncation, WebSocket |
| websockets | 17.4 | WebSocket |
| nginx source | `release-1.27.3` decision table (Python model, no nginx binary) | nginx 499/408 |
| PostgreSQL | 16.2 | PostgreSQL 53300, PostgreSQL deadlock |
| asyncpg | 0.32.0 | PostgreSQL 53300, PostgreSQL deadlock |
| pgserver | 0.1.4 | PostgreSQL deadlock live tests |
| `/bin/dash`, bash | dash, 5.2.37 | Linux exits |
| GNU coreutils `timeout` | 9.7 | Linux exits |
| Gunicorn | 27.0.1 | Gunicorn timeout |
| uvicorn | 0.54.0 | Gunicorn timeout |
| Redis | 6.2.14 (redislite 6.2.912183 wheel binary) | Redis OOM |
| redis-py | 8.1.0 | Redis OOM |
| OpenSSL | 3.5.7 (Python `ssl` module and CLI) | TLS alert 40 |
| curl | 8.14.1 | curl exit codes |
| OpenSSL | 3.5.10 (curl build) | curl exit codes |

## Tests and CI

A new library release is invisible to CI until its probe is rerun. Replay tests read the recorded
JSON under `results/`, the playbook tables and the saved sources, then compare the shipped module's
verdict with the record. Live tests start a loopback server, socket or child process with the pinned
versions above. Counts from `pytest --collect-only -q`:

| Playbook | Replay | Live | Total |
|---|---:|---:|---:|
| [nginx 499 vs 408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) | 25 | 8 | 33 |
| [HTTP truncation](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) | 18 | 30 | 48 |
| [WebSocket 1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) | 64 | 3 | 67 |
| [PostgreSQL 53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) | 50 | 0 | 50 |
| [PostgreSQL deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) | 69 | 5 | 74 |
| [Linux exits](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) | 41 | 2 | 43 |
| [UnicodeDecodeError](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) | 57 | 0 | 57 |
| [Gunicorn timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) | 55 | 3 | 58 |
| [asyncio task exception](playbooks/python/task-exception-was-never-retrieved-who-retrieves-the-asyncio-failure/) | 53 | 2 | 55 |
| [Redis OOM](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) | 108 | 8 | 116 |
| [TLS alert 40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) | 94 | 6 | 100 |
| [curl exit codes](playbooks/http/curl-exit-code-7-52-56-35-which-layer-ended-the-request/) | 43 | 8 | 51 |
| **Total** | **677** | **75** | **752** |

What the live tests start:

- HTTP truncation: 30 tests run a loopback Origin server and call `http.client`, requests, httpx
  and aiohttp against it.
- nginx: 8 tests open loopback sockets against the Python proxy in `sandbox/closer.py`.
- WebSocket: 3 tests start the loopback origin and intermediary.
- PostgreSQL deadlock: 5 tests start a private PostgreSQL 16.2 cluster with pgserver 0.1.4.
- Linux exits: 2 tests spawn child Python processes to exercise `run_watched` signal endings.
- Gunicorn timeout: 3 tests start Gunicorn 27.0.1 servers on loopback.
- asyncio task exception: 2 tests start fresh Python interpreters to compare a keeper with a bare
  discarded task.
- Redis OOM: 8 tests start `vendor/pkg/redislite/bin/redis-server`; without that 6.2.14 binary they
  are skipped and the other 108 pass.
- TLS alert 40: 6 tests open loopback TLS sockets with the standard library's `ssl` module and the
  test certificates in `certs/`.
- curl exit codes: 8 tests run the installed curl 8.14.1 against loopback servers for the eight
  headline endings and check the exit code in every run.

`.github/workflows/tests.yml` runs 4 of the 12 playbooks on every push and pull request (nginx 499
vs 408, HTTP truncation, WebSocket 1006 and PostgreSQL 53300) on Python 3.12. The other eight run
locally via `./run_all.sh`:

    ./run_all.sh                 # create .venv, install the pinned requirements, run all 12 playbooks
    ./run_all.sh --no-install    # use the current python3 and its installed packages

Each playbook can also be run from its own directory:

    cd playbooks/http/nginx-499-vs-408-which-side-ended-the-connection
    python3 -m pytest tests -q

A playbook that opens loopback sockets binds a port and is meant for a throwaway machine. The
PostgreSQL 53300 tests need no database; its probes start a private PostgreSQL 16.2 cluster from
`$PG_BIN`, `pg_ctl` on `PATH`, or the `pgserver` wheel. The Linux playbook needs only pytest; its
tests replay the recorded endings, check the shell-code arithmetic, verify every quoted manual line
against `sources/`, and run the two live child-process cases. The Redis playbook needs
`redis==8.1.0` and the bundled `vendor/pkg/redislite/bin/redis-server`. The TLS playbook needs only
pytest, with the test certificates in `certs/` (see `certs/README.md`). The Gunicorn timeout
playbook pins `gunicorn==27.0.1`, `uvicorn==0.54.0` and `pytest==8.3.4`. The PostgreSQL deadlock
playbook pins `asyncpg==0.32.0`, `pgserver==0.1.4` and `pytest==8.3.4`. The asyncio task
exception playbook needs only pytest and runs on the standard library. The curl exit code
playbook needs only pytest, the installed `curl` (8.14.1 for the recorded codes) and `openssl`
for its live loopback cells; its test certificates are in `probes/certs/`.

## Layout

    run_all.sh          run all 12 playbooks
    THIRD_PARTY.md      licenses for sources/, vendor/ and certs/
    playbooks/<category>/<slug>/
        README.md       short answer, measurement, how to run it, what it cannot tell you
        playbook.yaml   slug, category, article URL, date, test count
        sandbox/        the classifier module to copy (sandbox/<module>.py)
        probes/         measurement scripts, one JSON per probe
        results/        recorded probe output read by tests
        tests/          pytest
        sources/        quoted upstream lines and their fetch script, outside the MIT license
        vendor/         redis-server 6.2.14 binary (Redis playbook only), outside the MIT license
        certs/          test-only certificates and keys (TLS and curl playbooks only)

Categories: `http`, `data`, `linux`, `python`, `redis`, `tls`. Each playbook's module is a single
file under `sandbox/`; copy `sandbox/<module>.py` into your own handler, there is no package to
install.

## Write-ups

Each directory corresponds to one write-up on [techbobby.com](https://techbobby.com).

## Corrections

If a reproduction does not fail the way its notes say, open an issue with your kernel and Python
version. A playbook that stopped reproducing is a bug in the playbook, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE). Third-party material under `sources/` and `vendor/` is excluded from
the MIT license; see [THIRD_PARTY.md](THIRD_PARTY.md). The certificates under `certs/` are test-only
material generated for loopback tests; see
`playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/certs/README.md`.
