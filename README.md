# techbobby-playbooks

[![tests](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml/badge.svg)](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml)

Reproducible playbooks for HTTP, PostgreSQL, Linux process endings, Python text decoding, Gunicorn worker timeouts, Redis memory policies and TLS alert handling — measured on loopback or on one host, recorded, tested.

Ten playbooks, 646 replay tests. Each directory is the code behind one write-up at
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
| `ERROR: deadlock detected` (SQLSTATE `40P01`) | The server reports the deadlock only when a blocked backend's `deadlock_timeout` check fires (1s default, median 1,000.8 ms in the opposite-order cell). The waiter whose check fires first is aborted, usually the one that started waiting first; simultaneous starts split between both sides. | `ROLLBACK` and rerun the whole transaction with backoff; taking locks in one order prevents the cycle. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| The deadlock is reported about a second after the cycle closed | `deadlock_timeout` times the check, not the cycle: a 50 ms setting aborted the victim at 50.7 ms and 200 ms at 200.7 ms; a wait past the setting with no cycle completed with no error. | Lower `deadlock_timeout` for the session only if the delay matters; it needs superuser or SET privilege and does not prevent deadlocks. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| `canceling statement due to lock timeout` (`55P03`) or `could not obtain lock on row in relation "accounts"` (NOWAIT) | Not a deadlock: `lock_timeout` fired at its own 200.7 ms deadline and NOWAIT at 0.3 ms. Both leave the transaction aborted (`25P02`) until `ROLLBACK`. | `ROLLBACK`, then decide whether to retry; the server did not roll the transaction back for you. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| `could not serialize access due to concurrent update` (`40001`) in REPEATABLE READ | REPEATABLE READ waited for the other transaction's COMMIT and then refused the update at 301.1 ms; no cycle was involved. | Retry the whole transaction the same way as `40P01`; the same timing in READ COMMITTED waited and succeeded. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| `current transaction is aborted` (`25P02`) after a lock error, with or without a savepoint | Every lock error above leaves the transaction aborted until `ROLLBACK`. Inside a savepoint only the subtransaction is aborted, and locks taken before the savepoint stay held. | `ROLLBACK` before reusing the connection; a savepoint is not a way to retry in place. | [postgresql-deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) |
| exit status `137` with no other trace | A shell writes 128+9 for a kill, and a program that calls `exit(137)` writes the same 137. Python keeps `-9` and `+137` apart, the raw wait status keeps `9` and `35,072` apart, and `os.system()` returns the shell code shifted left eight bits because `/bin/sh` forked and waited. | Read the returncode or the raw wait status before naming a signal; a shell code alone names none. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `-9` with a flat cgroup `memory.events` `oom_kill` | The SIGKILL came from a manual kill, an eviction, or an OOM outside this cgroup. The status cannot name the sender; a counter that did not move rules the cgroup OOM killer out. | Record the returncode, the cgroup path and `memory.events` before and after; a rise in `oom_kill` names the killer, a flat counter sends you to whoever sent the signal. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `139` from a crash, and no core file | SIGSEGV ended the process; whether a core is written depends on `RLIMIT_CORE` and the core pattern, so a core-dumping signal guarantees nothing. | Turn on `faulthandler` for the faulting line and thread, and read `RLIMIT_CORE` before hunting a core file. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `143` in the log although the SIGTERM handler calls `sys.exit(0)` | The handler never decided the status: the default disposition ran. A handler that calls `sys.exit(143)` leaves an ordinary exit that the shell also prints as 143, so the shell code cannot tell them apart. | Log one line from inside the handler and exit with a status you chose; keep the Python returncode beside the shell code. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `124` from a step whose command should have said `143` or `137` | GNU `timeout` replaced the command's ending with its own 124; `-s KILL` returns 137 through a shell but -9 to a parent that spawns timeout itself. | Add `--preserve-status` when the command's own ending matters, and `--kill-after` for a child that ignores TERM. | [exit-137-vs-139-vs-143](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) |
| `'utf-8' codec can't decode byte 0x89 in position 0: invalid start byte` | A byte that cannot begin a character in the codec that was asked. The bytes are the ones somebody wrote — cp949 and cp1252 both read them — so the reader guessed the writer's codec, not the reverse. | Identify the writer before touching the reader: decode the same bytes under the two or three codecs the source could have used. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| `illegal multibyte sequence` from cp949 or euc-kr | The two Korean tables differ: euc-kr refused the four bytes `8c63b9e6` that cp949 read as `똠방`. | Widen the codec to cp949, or name the encoding the writer used, instead of replacing bytes. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| `unexpected end of data` or `truncated data` | The payload was cut, not mis-encoded: the character began and its bytes stopped at the end of the data. | Refetch, or compare the byte count with the declared length; a codec change here re-reads a truncated file as plausible garbage. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| Text that decoded without an exception and reads as `Œc¹æ` | Acceptance is not correctness: cp1252 accepted 15 of the 16 payloads, Korean UTF-8 among them, and invented the characters. | Two accepting candidates is a failure to detect, not a success: name a codec only when exactly one candidate accepts the bytes. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| A traceback offset that does not match the file (`start` 525 for a byte at 123,405) | `start` indexes the object being decoded, and a text stream decodes 8,192-byte buffers; the reader's line count stops at the piece that failed, 11 lines short here. | Decode the bytes once and count newlines before the offset: `line_of()` in the playbook's module. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| `ascii` codec named in a `UnicodeDecodeError` or `UnicodeEncodeError` on Python 3.7 or later | The codec came from the environment, not the data: with the C-locale coercion and the UTF-8 mode both off, stdout was `ascii`, and `PYTHONIOENCODING=ascii` broke the print while the file write still worked. | Name the encoding at the call; `-X warn_default_encoding` with `-W error::EncodingWarning` finds every bare `open()`. | [unicodedecodeerror](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) |
| `OOM command not allowed when used memory > 'maxmemory'` | The ceiling was reached, not a causal shortage: the policy found no key it may remove. With no TTL on any key, `noeviction` and all four `volatile-*` policies accepted 6,971 writes and refused the next; the three `allkeys-*` policies accepted all 15,000 and evicted 8,029. | Read `maxmemory_policy` and the TTL count in `INFO` before adding memory; a `volatile-*` policy with no TTL keys refuses exactly like `noeviction`. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| Reads answer at the ceiling, some writes still fail | Commands carrying `denyoom` are refused even when they only read: `SORT` without `STORE` answers with the OOM reply, while `GET`, `SCAN`, `DEL`, `EXPIRE` and `CONFIG SET` answered at the ceiling (14 of 36 commands). | Free keys with `DEL`/`UNLINK` or raise the ceiling with `CONFIG SET maxmemory`; `EXPIRE` is answered so a key can be given a TTL. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| A cache thrashes and the hit rate falls | An `allkeys-*` policy is evicting faster than the working set arrives; all three accepted 15,000 writes and evicted 8,029. `allkeys-lfu` kept all 600 hot keys under a scan where `allkeys-lru` kept a median of 410. | Compare `evicted_keys` with `keyspace_hits` before adding RAM; pick the eviction order by whether the workload scans or repeats. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| `noeviction` refuses while the process shows free memory | `maxmemory` is compared against `used_memory` (dataset plus 88.2 bytes of per-key overhead), not RSS and not `used_memory_dataset`. At the refusal the dataset was 88.8% of the ceiling; after `FLUSHALL`, used memory was 627,112 bytes while RSS was still 12,300,288. | Size the ceiling on `used_memory`, and budget the allocator separately: pages stay after a flush, and one 60,000-member `SADD` peaked 4,488,656 bytes past the ceiling. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| A replica holds more than its own `maxmemory` | `replica-ignore-maxmemory` defaults to `yes`, so the replica holds the master's dataset: 8,367,880 bytes against a 4 MiB ceiling with 0 evictions. With the flag off it evicted 2,821 keys and diverged from the master (2,177 against 5,001). | Remove `maxmemory` from replicas or keep it above the master's dataset; turning the flag off is a decision about what reads from a replica may miss. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| The process is killed with `used_memory` below `maxmemory` | The ceiling is checked before each command, not during it, so one large command's arguments take the process past the limit before the next check. | Leave margin below the container limit for the largest command's arguments and result, not only for the dataset. | [redis-oom](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) |
| `ssl.SSLError: [SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] ssl/tls alert handshake failure` | Alert 40 comes from five refusals — a TLS 1.2 cipher list, a TLS 1.3 ciphersuite list, a TLS 1.3 signature algorithm, a missing TLS 1.2 client certificate, or an SNI callback — and all five reach the client as the same alert 40 in six cells. | Read the server's own error string (`no shared cipher`, `no suitable signature algorithm`, `peer did not return a certificate`); the client's alert number does not separate them. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `TLSV13_ALERT_CERTIFICATE_REQUIRED` or `TLSV1_ALERT_UNKNOWN_CA` on the first read after `connect()` returned | Under TLS 1.3 the server's client-certificate alert arrives encrypted (a 19-byte type 23 record) after the handshake returned: 116 for a missing certificate, 48 for an untrusted CA. The same settings under TLS 1.2 fail inside the handshake, the missing certificate as alert 40. | Treat the phase separately from the alert number: a first-read failure is a certificate the server rejected, not a connection that never opened. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `CERTIFICATE_VERIFY_FAILED` (verify code 62) with `SSLV3_ALERT_BAD_CERTIFICATE` in the server log | A hostname mismatch is the client's own verdict: it sends alert 42 itself as a plaintext 7-byte record under Python's default middlebox-compatibility option (a 19-byte encrypted record once the option is cleared), and the server sends no alert. | Fix the certificate's names or the SNI, not the cipher list; an alert 42 the server received was sent by the client. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `TLSV1_ALERT_PROTOCOL_VERSION` (alert 70) in either direction | The version ranges do not overlap; OpenSSL answers 70 instead of 40. | Align the client's and server's version ranges; no cipher list change helps. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `TLSV1_UNRECOGNIZED_NAME` (alert 112) | The SNI callback rejected the name. The alert is a plaintext 7-byte record in both TLS versions, even under TLS 1.3, because the callback runs while the ClientHello is parsed. | Add the requested name to the certificate or the server's SNI configuration. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| handshake completed but the peer answered an empty stream or `WRONG_VERSION_NUMBER` | Not every look-alike is an alert: an ALPN mismatch completed the handshake with `selected_alpn_protocol()` returning `None`, a plain HTTP request to the TLS port got 0 bytes back (server `HTTP_REQUEST`), and a TLS ClientHello on a plain HTTP port got a 66-byte HTTP 400. | Check the port and the negotiated ALPN after connect: these send no alert from the server. | [tls-alert-40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) |
| `WORKER TIMEOUT` during an ordinary request | The arbiter read the sync worker's heartbeat file older than `--timeout` at its one-second tick: the setting plus 0 to 1 s (1,000 to 2,000 ms at `--timeout 1`, median 1,459.0 ms in this harness), never exactly at the setting. The heartbeat is touched only between requests. | Raise `--timeout` above your longest request, or move the work off the request. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| A request just over `--timeout` passes sometimes and dies other times | The kill needs an arbiter tick in the overrun: a 1.1 s request under `--timeout 1` answered 200 in 4 of 5 phases and was killed once, at about 1.06 s (1,057 ms). A request a full second over the setting dies every time. | Size `--timeout` well above the longest request instead of at its edge. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| Client got a 500 of 244 bytes or a 200 cut at 151 bytes on a timed-out request | The stock sync worker's SIGABRT becomes `SystemExit(1)`: headers unsent gives a 244-byte 500 and exit status 0; headers already sent cut the 200 after 151 bytes, then EOF. | Check whether headers had gone out before reading a timeout as a slow response. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| `Worker (pid:N) was sent SIGKILL! Perhaps out of memory?` after a `WORKER TIMEOUT` | The arbiter's second strike one tick after an ignored SIGABRT (1,001.6 ms, RSS 19,724 KB), or a worker killed at the `--graceful-timeout` deadline; the line never reads memory. With no `WORKER TIMEOUT` before it and no OOM record in `dmesg` or `memory.events`, an outside SIGKILL is the first suspect. | Read the line before it; check the kernel record only when there was no timeout line. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| The same 3.0 s request answers 200 under gthread or UvicornWorker | gthread keeps notifying while a thread serves (200 in 3,002.0 ms at `--timeout 1`). UvicornWorker's notify cadence is 1,002.9 ms, longer than `--timeout 1`, which killed 4 of 35 healthy awaits (2 of 5, then 2 of 30); `--timeout 2` answered 200 in 15 of 15. | Use gthread for blocking I/O; keep UvicornWorker's timeout several seconds above its one-second cadence. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| A GIL-holding C call or a blocking `time.sleep` in a handler times out | Both stop the heartbeat loop: a regex call holding the GIL for 3,817.6 ms ended gthread in SIGKILL one tick after the timeout with no SIGABRT line, and a 3.5 s `time.sleep` on UvicornWorker timed out in 5 of 5 runs at about 1.8 s at `--timeout 2`. | Move blocking calls off the event loop and GIL-holding C calls to a thread or process. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |
| Slow import at startup under `--timeout 1`, or `Reason: Worker failed to boot.` | A slow import is not timed out in Gunicorn 27.0.1: a 2,500 ms import served at 2,558.2 ms with 0 timeout lines. A broken import halts the master with exit code 3 after 114.8 ms. | Use `--preload` for slow imports; treat `Worker failed to boot.` as exit code 3, not a timer. | [gunicorn-worker-timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) |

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
PostgreSQL, signal, text-decoding, Gunicorn, Redis and TLS runs), 4 vCPUs, loopback TCP, and the library versions each
playbook's `playbook.yaml` lists — requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0, aiohttp 3.14.5,
websockets 17.4, PostgreSQL 16.2 with asyncpg 0.32.0, /bin/dash with bash 5.2.37 and coreutils
timeout 9.7, Gunicorn 27.0.1 with uvicorn 0.54.0, Redis 6.2.14 (the redislite 6.2.912183 wheel) with redis-py 8.1.0 over a unix socket, and
OpenSSL 3.5.7 through Python 3.12.16's `ssl` module and the OpenSSL command line client over loopback.

## What the tests check

The tests verify the record, not the libraries. `pytest` replays every recorded ending through the
shipped module — the JSON under `results/` where a playbook ships one, the ending table and the proxy
where the record is the code — and fails when a verdict and its record disagree. It does not call
requests, httpx, aiohttp, websockets, asyncpg, nginx, Redis or a decoder again, except the Redis
playbook's eight live tests, which start the recorded 6.2.14 binary to exercise `guard_write()`'s
retry and no-candidate branches, the TLS playbook's live tests, which open loopback sockets
with Python's `ssl` module against the test certificates in `certs/`, and the PostgreSQL
deadlock playbook's five live tests, which start a private PostgreSQL 16.2 cluster to exercise
`lockguard.retry_transaction` on a deadlock, an ordered control, the retry pair, a lock timeout
and a cancellation, and the Gunicorn timeout playbook's three live tests, which start
gunicorn 27.0.1 servers on loopback; a new library release is invisible to CI until a probe is rerun.
Nothing here is a benchmark, and every figure was produced on one host; the Linux, Python, Redis
and TLS playbooks also quote vendor documentation, and every quotation sits in a blockquote with
its source and is re-checked against the downloaded page in `sources/`.

The nginx playbook is a Python reverse proxy that runs the nginx 1.27.3 decision table over real
sockets; no nginx binary was measured, and its README says so before the first table.

## Roadmap

Done, each with tests and a record:

- [x] nginx `499` vs `408` — which side ended the connection
- [x] `IncompleteRead` vs `ChunkedEncodingError` — four names for one cut body
- [x] WebSocket close code `1006` — the endings that are not a close frame
- [x] PostgreSQL `53300` — the last slot and the queue
- [x] PostgreSQL deadlock `40P01` — `deadlock_timeout` times the abort, the four look-alikes and the savepoint lock rule
- [x] Linux `137` / `139` / `143` — the kernel's signal against the shell's `128+n`
- [x] `UnicodeDecodeError` — the byte offset, the cut payload and the handler that keeps a key
- [x] Redis `OOM command not allowed` — the policy, the volatile pool and the five states
- [x] TLS alert 40 `SSLV3_ALERT_HANDSHAKE_FAILURE` — five causes, one name and the record on the wire
- [x] Gunicorn `WORKER TIMEOUT` — a stale heartbeat, one SIGABRT, then SIGKILL (sync, gthread, UvicornWorker)

Next: Linux `ECONNRESET` / `EPIPE` / `ETIMEDOUT` on a socket write, TLS `close_notify` vs a
`bad record mac` alert, and `asyncio.TimeoutError` vs `CancelledError`. Each one lands with its
probes, its JSON and its tests in the same commit.

## Running the tests

    for p in playbooks/http/nginx-499-vs-408-which-side-ended-the-connection \
             playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body \
             playbooks/http/websocket-close-code-1006-endings-not-a-close-frame \
             playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue \
             playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim \
             playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n \
             playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line \
             playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill \
             playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does \
             playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes
    do
        (cd "$p" && python3 -m pytest tests -q) || exit 1
    done

`.github/workflows/tests.yml` runs that test run for each playbook in a matrix on every push and
pull request, on Python 3.12, installing that playbook's `requirements.txt` first where it has one.
The matrix lists the nginx, truncation, WebSocket and PostgreSQL 53300 playbooks; the Linux,
Python, Gunicorn timeout, Redis, TLS and PostgreSQL deadlock playbooks, until they join the matrix, run the same
line from their own directory:

    cd playbooks/http/nginx-499-vs-408-which-side-ended-the-connection
    python3 -m pytest tests -q

The truncation, websocket and Redis playbooks install their own `requirements.txt` first, because
their tests drive requests, urllib3, httpx, aiohttp, websockets, h11 and redis-py. A playbook that
opens sockets binds loopback ports and is meant for a throwaway machine. The PostgreSQL 53300
playbook's tests need no database; its probes start a private PostgreSQL 16.2 cluster from
`$PG_BIN`, from `pg_ctl` on `PATH`, or from the `pgserver` wheel. The PostgreSQL deadlock
playbook's tests include five live cases that start the same kind of private cluster, so its
`requirements.txt` pins `asyncpg==0.32.0`, `pgserver==0.1.4` and `pytest==8.3.4`. The Linux
playbook needs nothing beyond pytest:
its tests replay the recorded endings, check the shell-code arithmetic and verify every quoted
manual line against the downloaded file in `sources/`. The Redis playbook needs `redis==8.1.0` and
the bundled `vendor/pkg/redislite/bin/redis-server`; without that 6.2.14 binary its eight live tests
are skipped and the other 108 pass. The TLS playbook's `requirements.txt` pins only pytest: its
tests replay the recorded matrix and open loopback TLS sockets with the standard library's `ssl`
module and the test certificates in `certs/`. The Gunicorn timeout playbook's `requirements.txt`
pins `gunicorn==27.0.1`, `uvicorn==0.54.0` and `pytest==8.3.4`; its tests run three live gunicorn
servers on loopback.

## Layout

    playbooks/<category>/<slug>/
        README.md       the short answer, what it measured, how to run it, what it cannot tell you
        playbook.yaml   slug, category, article URL, date, test count
        sandbox/        the module under test
        probes/         the measurement scripts, one JSON per probe
        results/        the recorded output, where a test reads it
        tests/          pytest
        sources/        the quoted lines, with the script that fetches them

Categories: `http`, `data`, `linux`, `python`, `redis`, `tls`.

## Corrections

If a reproduction does not fail the way its notes say, open an issue with your kernel and Python
version. A playbook that stopped reproducing is a bug in the playbook, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE).
