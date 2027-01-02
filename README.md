# techbobby-playbooks

[![tests](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml/badge.svg)](https://github.com/TechBobby2/techbobby-playbooks/actions/workflows/tests.yml) (CI: 37/37 playbooks)

Thirty-seven reproductions of operational errors. Each playbook has a probe that records its
output as JSON, a small classifier in `sandbox/` to copy into your own handler, and pytest checks
that compare the record with the verdict.

- Measured on one Linux VM (4 vCPUs; kernel 6.12.118, host build string `6.12.118-guest-1.2`,
  for the first twelve playbooks and 6.12.123-guest-1.2 for the thread limit, content-encoding,
  CLOSE_WAIT, ModuleNotFoundError, 431 header-limit, JSONDecodeError, SQLite readonly
  database, recursion limit, executor shutdown, 413 body-limit, asyncpg connection,
  PermissionError errno 1 EPERM, SSL WRONG_VERSION_NUMBER, asyncio CancelledError,
  MemoryError RAM or RLIMIT_DATA, ERR_TOO_MANY_REDIRECTS hop-limit, ImportError cannot
  import name, ENOENT errno 2, the offset-naive/aware datetime, the dictionary changed
  size during iteration, the sqlite3 UNIQUE constraint, the ssl.SSLWantReadError, the
  RuntimeError no current event loop, the 407 Proxy Authentication Required and the
  sqlite3.ProgrammingError thread guard playbooks;
  loopback sockets where a playbook uses them (the 407 playbook starts its own loopback
  proxy), fresh child interpreters for the asyncio task exception, asyncio CancelledError,
  thread limit, MemoryError and 407 playbooks); no proxy beyond that loopback lab, no load
  balancers and no real networks are in these numbers, and nothing here is a benchmark.
- The nginx playbook is a Python model of the nginx 1.27.3 decision table; no nginx binary was
  measured.
- Most tests replay recorded JSON and tables, so a new library release stays invisible until its
  probe is rerun. A few live tests start local servers or child processes with the pinned versions
  listed below.

## Quickstart

    git clone https://github.com/TechBobby2/techbobby-playbooks.git && cd techbobby-playbooks
    python3 -m pip install pytest
    python3 -m pytest playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/tests -q

That runs the Linux exit-code playbook in a few seconds with only pytest installed. `./run_all.sh`
runs all thirty-seven playbooks.

## What a measurement looks like

One matrix from this repo, the truncation playbook: a 1,000-byte body that stops at 400, four
readers, the same cut, reset and stall.

| Ending | `http.client` | requests | httpx | aiohttp |
|---|---|---|---|---|
| Content-Length cut, FIN | `IncompleteRead`, 400 bytes on the exception | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Content-Length cut, reset | `ConnectionResetError` | `ChunkedEncodingError` | `ReadError` | `ClientPayloadError` |
| Body stalls, no close | `TimeoutError` | `ConnectionError` | `ReadTimeout` | `TimeoutError` |
| No terminal chunk | `IncompleteRead`, 300 bytes in `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Bad chunk-size line | `IncompleteRead`, empty `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientResponseError` |

630 recorded calls, five runs per cell, in `results/02_matrix.json` of that playbook. Five endings,
ten distinct exception classes: a handler that switches on one class catches one of the five.

## Find your error

Each playbook README has the full short answer, the measurement table it came from, and the module
call that reproduces it. Figures are five runs per cell unless noted (the asyncio task exception
playbook uses 35, the curl exit code, thread limit and content-encoding playbooks 7), rounded here;
the READMEs keep the recorded precision.

| You see | Playbook | One-line answer |
|---|---|---|
| `IncompleteRead`, `ChunkedEncodingError`, `RemoteProtocolError`, `ClientPayloadError`, or a short body with no exception | [HTTP truncation](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) | A body ended early, and the exception name depends on the client library and how it ended. Retry idempotent methods, and retry `POST`/`PATCH` only with a server-honoured idempotency key. |
| Close code `1006`, with sent `1002`/`1007`/`1011` or no close frame | [WebSocket 1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) | `1006` means no close frame arrived. Fix refused frames (`1002`/`1007`) instead of backing off; on a lost transport reconnect and treat the last message as unsent. |
| `53300` (`remaining connection slots are reserved for roles with the SUPERUSER attribute`, `sorry, too many clients already`), or an empty `TimeoutError` from a pool call | [PostgreSQL 53300](playbooks/data/postgresql-53300-too-many-clients-last-slot-and-the-queue/) | The role reached its slot limit, not `max_connections`. Size the pool to the slots the role can get, keep the call stage (`connect`, `acquire`, `query`) in the log, and `ROLLBACK` after a server-side timeout. |
| `ERROR: deadlock detected` (`40P01`), or look-alikes `55P03`, `40001`, `25P02` | [PostgreSQL deadlock](playbooks/data/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/) | The abort lands on the blocked backend whose `deadlock_timeout` check fires first. `ROLLBACK` and rerun the whole transaction with backoff; take locks in one order. |
| Exit status `137`, `139`, `143`, `124`, or Python returncode `-9` | [Linux exits](playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/) | Shells print `128 + signal`; a negative `Popen.returncode` names the signal, and `+137` is `exit(137)`. Check the cgroup `oom_kill` delta and `RLIMIT_CORE` before naming a cause. |
| `'utf-8' codec can't decode byte 0x89 in position 0: invalid start byte`, `illegal multibyte sequence`, `unexpected end of data` | [UnicodeDecodeError](playbooks/python/unicodedecodeerror-byte-offset-names-the-codec-not-the-line/) | `0x89` at position 0 is the first byte of a PNG: check the file signature first. The reason string says whether the encoding differs (`invalid start byte`) or the payload was cut (`unexpected end of data`). |
| `OOM command not allowed when used memory > 'maxmemory'`, or a replica above its `maxmemory` | [Redis OOM](playbooks/redis/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/) | The policy found no key it may evict: `noeviction` and `volatile-*` stop at the ceiling, `allkeys-*` evict. Free keys, raise `maxmemory`, or choose the policy by whether the keys carry a TTL. |
| `SSLV3_ALERT_HANDSHAKE_FAILURE` (alert 40), `TLSV13_ALERT_CERTIFICATE_REQUIRED` on the first read, `CERTIFICATE_VERIFY_FAILED` (62), `TLSV1_ALERT_PROTOCOL_VERSION` (70) | [TLS alert 40](playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/) | Alert 40 has five causes; only the server's error string (`no shared cipher`, `no suitable signature algorithm`, `peer did not return a certificate`) separates them. Under TLS 1.3 client-certificate alerts arrive on the first read. |
| `WORKER TIMEOUT`, a 244-byte 500 or a 200 cut at 151 bytes, `Worker (pid:N) was sent SIGKILL! Perhaps out of memory?` | [Gunicorn timeout](playbooks/python/gunicorn-worker-timeout-stale-heartbeat-sigabrt-sigkill/) | The arbiter checks the sync worker's heartbeat file on a 1 s tick, and the stamp moves only between requests. Set `--timeout` above the longest request; `Perhaps out of memory?` does not read memory. |
| `Task exception was never retrieved`, `_GatheringFuture exception was never retrieved`, or a warning silenced after `task.cancel()` | [asyncio task exception](playbooks/python/task-exception-was-never-retrieved-who-retrieves-the-asyncio-failure/) | The warning fires when the last reference to a failed task is dropped. Read the outcome once (`await`, `task.exception()`, or a done callback) or keep the task in a `TaskKeeper`. |
| nginx logs `499`, `408`, or `400` with `$body_bytes_sent` 0 (Python model, not nginx binary) | [nginx 499 vs 408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) | `499` is a client that left after a complete request and before any response byte, `408` a between-reads timer, `400` a head or body that never finished. Read `rt` and `urt` together. |
| curl exit `7`, `35`, `52`, `56` (or `18`, `60`, `58`), `Empty reply from server` | [curl exit codes](playbooks/http/curl-exit-code-7-52-56-35-which-layer-ended-the-request/) | The exit code names the layer that stopped: `7` connect, `35` TLS handshake, `52` empty reply, `56` receive error, `18` short body. Retry only transient codes (`7`, `18`, `28`, `35`, `52`, `56`). |
| `RuntimeError: can't start new thread`, `BlockingIOError: [Errno 11]`, `pthread_create failed`, `java.lang.OutOfMemoryError: unable to create native thread` | [pthread_create thread limits](playbooks/linux/pthread-create-failed-rlimit-nproc-rlimit-as-or-threads-max/) | One errno 11 names no limit: RLIMIT_NPROC counts threads per real UID (253 at 256), RLIMIT_AS counts each thread's stack (13 at a 128 MB cap with an 8 MB stack, 108 at 1 MB), and threads-max, pid_max and cgroup pids.max were not reached. Count the uid's threads before raising a limit. |
| `ContentDecodingError`, `httpx.DecodingError`, `aiohttp.ClientPayloadError`, curl exit `61`, `incorrect header check` / `incorrect data check`, or a gzip body cut in half with no error | [Content-Encoding gzip](playbooks/http/contentdecodingerror-when-the-gzip-header-and-the-body-disagree/) | The header says gzip and the body is not, or is cut: five decoding clients raise on a plain body, but a stream cut in half (40-byte prefix) or missing its trailer (145 bytes) comes back with no error. Decode strictly and require the `eof` flag. |
| `CLOSE_WAIT` rows piling up in `/proc/net/tcp`, one side never calling `close()`, `FIN_WAIT2` or `TIME_WAIT` mistaken for the leak | [CLOSE_WAIT sockets](playbooks/linux/too-many-close-wait-sockets-the-side-that-never-called-close/) | The state sits on the side that has not called `close()`: held rows carry a non-zero inode and an open fd, unaccepted backlog rows print inode 0 beside a LISTEN row. Without `SO_KEEPALIVE` no sysctl expires an idle CLOSE_WAIT socket; close in `finally` and run `find_owners()` as root. |
| `ModuleNotFoundError: No module named 'app'` from a script path while `python -m app.main` works from the root | [ModuleNotFoundError script root](playbooks/python/modulenotfounderror-script-folder-is-not-the-project-root/) | A script launch prepends the script's folder at sys.path[0], not the project root; run `python -m app.main` from the root, put the root on `PYTHONPATH`, or insert it at the top of the script. `-P` and `PYTHONSAFEPATH` drop entry 0; `-I` ignores `PYTHONPATH` too. |
| `ImportError: cannot import name 'A' from partially initialized module 'a' (most likely due to a circular import)`, `AttributeError: partially initialized module ...`, or a local `random.py` / `email.py` shadow with no hint | [ImportError cannot import name](playbooks/python/importerror-cannot-import-name-partial-module-cycle-or-shadow/) | The name in the line is the module loaded first inside a cycle: move the import on the side that uses it only inside a function (exit 0 under all three entry orders), and remember the deferred fix removes that name from the module's exports. A no-hint ImportError with a path inside your folder is a stdlib shadow (`err.name in sys.stdlib_module_names` plus `err.path` in folder); a `ModuleNotFoundError` ending `is not a package` is a local `email.py` (test `err.name.partition('.')[0]`). `importcycle.py` classifies the line and finds a top-level cycle. |
| `[Errno 2] No such file or directory`, `FileNotFoundError`, a broken symlink that `ls` still lists, a missing `#!` interpreter, a CRLF shebang, a missing ELF loader (`PT_INTERP`), or `env: 'python3\r': No such file or directory` | [ENOENT errno 2](playbooks/linux/enoent-errno-2-no-such-file-or-directory-which-name-is-missing/) | The path in the error is the name the call was given, not always the missing file: 4 of 15 fixtures name a path that `lexists()`, and a deleted working directory names nothing. Resolve a file beside the script against `__file__`, compare Unicode names in NFC over `os.listdir()`, and read `errno` and `filename` from the exception; `enoent.py` names one of 17 verdicts. |
| `431 Request Header Fields Too Large`, `414 URI Too Long`, or `400` from uvicorn or aiohttp on a large header | [431 header limits](playbooks/http/431-request-header-fields-too-large-gunicorn-uvicorn-aiohttp/) | gunicorn stops a field line at 8,188 bytes and 100 fields (414/431), aiohttp answers 400 at 8,203 line / 8,198 field / 128 headers, http.server allows 65,534 and 99 fields, and uvicorn httptools stops the line at 65,548 while a plain pip install picks h11 (16,384-byte buffer). gunicorn's `--limit-request-field_size 0` does nothing. |
| `JSONDecodeError: Expecting value: line 1 column 1 (char 0)`, `Unexpected UTF-8 BOM (decode using utf-8-sig)`, or a 422 `json_invalid` / 500 on a bad JSON body | [JSONDecodeError Expecting value](playbooks/http/jsondecodeerror-expecting-value-line-1-column-1-char-0/) | The message names where parsing stopped, not why: empty bodies, HTML pages, plain text and gzip bytes all say char 0. `json.loads(bytes)` strips a UTF-8 BOM that `json.loads(str)` refuses, and httpx parses `content` while requests parses `text`, so they disagree on the BOM, latin-1 and UTF-16 responses. FastAPI answers 422 `json_invalid` for a model and 500 for a raw `request.json()`; Flask answers 400 HTML. `pos` counts characters, not bytes: add the codec and the BOM for the raw offset. |
| `SQLITE_READONLY` (8), `SQLITE_READONLY_DIRECTORY` (1544), `SQLITE_READONLY_DBMOVED` (1032), `SQLITE_READONLY_ROLLBACK` (776), or `sqlite3.OperationalError: attempt to write a readonly database` | [SQLite readonly database](playbooks/data/sqlite3-operationalerror-attempt-to-write-a-readonly-database/) | One sentence hides four read-only codes and a directory code. Read `exc.sqlite_errorcode`: 8 is a file mode, `mode=ro` or `query_only`; 1544 a 0555 folder (WAL fails the `SELECT`); 1032 an unlinked file; 776 a synced hot journal. Fix, then open a new connection; `busy_timeout` never waits on it. `sqlguard.py` names the owner, the mount flag and the fix in one line. |
| `RecursionError: maximum recursion depth exceeded`, `... while getting the repr of an object`, `... while decoding a JSON array from a unicode string`, `... while pickling an object`, or a suffix-less stop far below the Python limit | [RecursionError C limit](playbooks/python/recursionerror-maximum-recursion-depth-exceeded-c-limit/) | CPython 3.12-3.13 has two counters: `sys.setrecursionlimit()` (default 1,000) and a fixed C limit of 10,000. Read the suffix for the C caller and `failure_depth(exc)` when there is none; below about 1,880 KiB of stack plain `repr()` dies by SIGSEGV before any RecursionError. `recurguard.py` names the limit and estimates the depth. |
| `RuntimeError: cannot schedule new futures after interpreter shutdown`, `... after shutdown`, `Executor shutdown has been called`, `Event loop is closed`, `can't register atexit after shutdown` | [executor shutdown](playbooks/python/runtimeerror-cannot-schedule-new-futures-after-interpreter-shutdown/) | The pool's own `_shutdown` flag gives the short message and the module global gives the long one; asyncio keeps its own flag. Call `shutdown(wait=True)` before main returns, own the work with a non-daemon thread and `join()` it; `SubmitGate` turns a late `submit()` into a counted `None` (droppable work only). |
| `413 Request Entity Too Large`, `413 Content Too Large`, `Maximum request body size 1048576 exceeded.`, `Part exceeded maximum size of 1024KB.`, or a chunked upload cut with no 413 | [413 Request Entity Too Large](playbooks/http/413-request-entity-too-large-nginx-content-length-chunks/) | nginx refuses from `Content-Length` at header time (1m = 1,048,576 bytes; 1,048,577 -> 413); aiohttp counts only in `read()`, `post()` and `multipart()`'s `part.read()`, so a handler that never reads, `request.content.iter_chunked()` or a `part.read_chunk()` loop reads 2 MiB without a 413. FastAPI's 1 MiB `max_part_size` returns 400 for a text field, and `await request.form(max_part_size=...)` raises it. `payloadlimit.py` names the layer and the limit. |
| `InterfaceError: cannot perform operation: another operation is in progress`, `connection has been released back to the pool`, `current transaction is aborted` (25P02), `connection was closed in the middle of operation` (08003) | [asyncpg: another operation in progress](playbooks/python/asyncpg-cannot-perform-operation-another-operation-is-in-progress/) | asyncpg raises the message before any SQL when a second call meets one in flight on one Connection: 2 callers fail in 11.17 µs, 5 in 2.16 µs, 20 in 1.49 µs, and the next `SELECT 1` still works. Two guards raise the same text (`_Atomic.__enter__` for statement calls, `Protocol._check_state` for execute() without arguments, BEGIN, a cursor fetch and the pool reset). Await the cancelled task (0.41 ms) and the next query waits 1.45 ms for the server's cancel; `pool.release()` while busy kills the connection with 08003. `connbusy.py` classifies the text and `one_at_a_time(conn)` serialises one Connection, pool proxy included. |
| `PermissionError: [Errno 1] Operation not permitted`, EPERM (1) vs EACCES (13), `CapEff` / `CapBnd`, `CAP_NET_RAW`, `CAP_SYS_NICE`, `CAP_CHOWN`, `SECCOMP_RET_ERRNO` | [PermissionError errno 1 EPERM](playbooks/linux/permissionerror-errno-1-operation-not-permitted-eperm-not-eacces/) | errno 1 is a policy refusal, not mode bits: 24 capability-gated calls (CapEff 0 against 41 CapBnd bits) returned EPERM; 14 filtered calls split into 5 EPERM (two with no capability named), 5 ENOSYS likely from the filter and 4 calls let through; EACCES 13 answered a 0000 file, port 80, a low nice value and an ICMP datagram socket. `eperm.py` (`explain()`) names the gate, the capability and whether it sits in CapBnd and CapEff; three sysctls that read 1 here still leave CAP_BPF or CAP_SYSLOG a way past (modules_disabled 1 does not). |
| `ssl.SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number`, `0A00010B` (curl exit 35), `SSL handshake has read 5 bytes`, `[SSL] record layer failure` | [SSL WRONG_VERSION_NUMBER](playbooks/tls/ssl-wrong-version-number-https-to-plain-text-port/) | The first five bytes from the peer are not a `0x03xx` record header: if they start `HTTP/` the port speaks plain HTTP and this URL belongs on `http://`; any other bytes are another protocol, so use that service's client. 42 cells x 5 runs: 20 WRONG_VERSION_NUMBER, 8 HTTP_REQUEST, 6 UNEXPECTED_MESSAGE, 3 EOF, 2 alert 40, 1 alert 70, 1 CONNECT, 1 timeout; ten clients print the same reason; after the first record a version mismatch is alert 70 and `[SSL] record layer failure`. `wvn.py` names the gate and the change. |
| `asyncio.CancelledError` at shutdown, `task.cancelled()` False with `cancelling()` 1, `asyncio.timeout()` never raises TimeoutError, `wait_for` returns late, `shield` leaves its inner running, `Task was destroyed but it is pending!` | [asyncio CancelledError](playbooks/python/asyncio-cancellederror-where-it-lands-and-the-except-that-hides-it/) | `CancelledError` is thrown in at the next suspending await, and a bare `except` that returns leaves `cancelling()` 1. Replace `await task` with `gather(task, return_exceptions=True)` and re-raise any `Exception`; in the shield handler `await asyncio.shield(inner_task)` and re-raise. `cancelscope.py` names the gate and the change. |
| `MemoryError: Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type float64`, a built-in `MemoryError` with no message, `[Errno 12] Cannot allocate memory` from `mmap(MAP_PRIVATE)`, or `RLIMIT_RSS` that refuses nothing | [MemoryError RAM or RLIMIT_DATA](playbooks/linux/memoryerror-unable-to-allocate-ram-or-rlimit-data/) | The ceiling follows `RLIMIT_DATA` (2,042 down to 250 MiB as the limit goes 2,048 to 256 MiB at fixed RAM), not the RAM; numpy's import spends 161 MiB of it before any array exists (345 against 506 MiB at a 512 MiB limit), `RLIMIT_RSS` refused nothing, `mmap(MAP_PRIVATE)` raises OSError errno 12, and a built-in `MemoryError` carries no message. `memscope.py` computes exact bytes from shape and dtype and names the gate; one dtype step down halves the request. |
| `ERR_TOO_MANY_REDIRECTS`, `TooManyRedirects: Exceeded 30 redirects.`, `Exceeded maximum allowed redirects.`, `Maximum (50) redirects followed` (curl exit 47), `HTTPError 302 ... would lead to an infinite loop` | [ERR_TOO_MANY_REDIRECTS hop limit](playbooks/http/err-too-many-redirects-10-20-30-50-hops-which-client-stops/) | The same chain ends at six hop counts: urllib 10, requests 30, httpx 20, aiohttp 9, curl 50, Chromium 19 for a documented 20; only curl's message names the number, and urllib's loop detector fires at 9 requests on a two-URL loop. 301/302/303 turn POST into GET, 307/308 keep it (urllib refuses POST on 307/308); every client but urllib strips Authorization on another port; Chromium caches a 301 or 308 and asks again after a 302. `hopscope.py` names the client from one error line, gates a hop count (limit 0 accepted) and suggests one action. |
| `TypeError: can't compare offset-naive and offset-aware datetimes`, `can't subtract offset-naive and offset-aware datetimes`, `==` silently False, `dict` `KeyError` on a datetime key | [offset-naive and offset-aware datetimes](playbooks/python/cant-compare-offset-naive-and-offset-aware-datetimes-utcnow/) | Four of seven operations on a naive/aware pair raise TypeError, `==` and `in` return False and a dict lookup raises KeyError. Change the producer to `datetime.now(timezone.utc)`; a naive `.timestamp()` and `astimezone()` read host local time (Seoul -32,400 s, London 0 s in December and -3,600 s in July). `tzguard.py` names the pair and its CLI exits 0 aware, 1 input, 2 mixed, 3 naive. |
| `RuntimeError: dictionary changed size during iteration`, `dictionary keys changed during iteration`, `Set changed size during iteration`, `OrderedDict mutated during iteration`, `deque mutated during iteration`, or a loop that ends without an error after one key | [dictionary changed size during iteration](playbooks/python/runtimeerror-dictionary-changed-size-during-iteration-threads-copy/) | A dict iterator compares the size it saw at creation with `ma_used`; a same-size delete-plus-add passes that check and raises the keys-changed message later. Snapshot first (`for k in list(d):`, `for k, v in list(d.items()):`), or copy under the lock that guards the writes (`dictloop.py`: `LockedDict.swap()`); `json.dumps(d, indent=1)` on 3.12 and `json.dumps(d, default=fn)` are no snapshot either. |
| `sqlite3.IntegrityError: UNIQUE constraint failed: users.email` (or `: t.id`, `: index 'ux'`, `: t.a, t.b`), or a duplicate that raised nothing under a NULL or a letter case | [sqlite3 UNIQUE constraint failed](playbooks/python/sqlite3-integrityerror-unique-constraint-failed-conflict-clauses/) | The message and code separate six constraint kinds: primary key 1555, UNIQUE 2067, NOT NULL 1299, CHECK 275, FOREIGN KEY 787 and a trigger's RAISE 1811. Use `ON CONFLICT(email) DO UPDATE` for a profile sync and `DO NOTHING` + `rowcount 0` (409) for a signup; `INSERT OR IGNORE` swallows UNIQUE, NOT NULL and CHECK but still raises 787 on a foreign key. `sqliteconflict.py` builds the clause and reads `sqlite_errorname`. |
| `ssl.SSLWantReadError: The operation did not complete (read) (_ssl.c:2581)`, `SSLWantWriteError`, `The operation did not complete (write) (_ssl.c:2428)`, `do_handshake_on_connect`, `select()` readable but `recv()` raises SSLWantReadError, `BAD_LENGTH` after a `send()` retry | [ssl.SSLWantReadError](playbooks/python/ssl-sslwantreaderror-the-operation-did-not-complete-wait-on-what/) | The two classes are `SSLError`s (errno 2 read, 3 write), not `BlockingIOError`. Take the wait direction from the exception and retry the same call before one deadline: after `recv(1)` of a 100-byte record 99 bytes sit in `pending()` while `select()` is blind, a TLS 1.3 session ticket makes a fresh socket readable with no application data (1 to 2 events per run), and a retry after `SSLWantWriteError` (or `send_all()` `TimeoutError`) must pass the same bytes or close the connection. `sslwant.py` holds the loop. |
| `RuntimeError: There is no current event loop in thread 'MainThread'`, `no running event loop`, `Event loop is closed`, `asyncio.run() cannot be called from a running event loop` | [RuntimeError no current event loop](playbooks/python/runtimeerror-no-current-event-loop-in-thread-mainthread/) | The message is an empty thread-local slot. On 3.12 the first `get_event_loop()` in a fresh main thread creates a loop with one DeprecationWarning; `asyncio.run()` clears the slot on return when it builds the loop itself, a closed loop stays current, and a worker thread never has one. On 3.14 the first call raises. `asyncio.run()` needs no current loop and costs 47.716 µs against 0.204 µs for a cached loop; `loopguard.py` gives a thread its own loop and classifies the messages. |
| `407 Proxy Authentication Required` as a response or `ProxyError: 407 Proxy Authentication Required` on CONNECT, `Tunnel connection failed: 407 Proxy Authentication Required`, `ClientHttpProxyError: 407, message='Proxy Authentication Required'`, curl exit 56 on HTTPS or exit 0 with the proxy's body on HTTP, `HTTP_PROXY` ignored by curl, a `NO_PROXY` CIDR or port entry ignored | [407 Proxy Authentication Required](playbooks/http/407-proxy-authentication-required-connect-credentials-no-proxy/) | Plain HTTP hands the 407 back as a response in requests, httpx, aiohttp and curl, while HTTPS fails inside CONNECT under a different name in each client; a 407 always comes from the proxy. Put percent-encoded credentials in the proxy URL, set the lower-case `http_proxy`, keep `NO_PROXY` entries as hosts or IPs, give aiohttp `proxy=` or `trust_env=True`, and reuse one Session: a fresh HTTPS call took 6.312 ms against 0.467 ms direct. |
| `sqlite3.ProgrammingError: SQLite objects created in a thread can only be used in that same thread. The object was created in thread id N and this is thread id M.`, `Cannot operate on a closed database`, `Recursive use of cursors not allowed.` | [sqlite3.ProgrammingError thread guard](playbooks/python/sqlite3-programmingerror-sqlite-objects-created-in-a-thread/) | The connection records the thread that ran `connect()`: 18 of 25 sqlite3 calls raise from another thread, while `interrupt()` and five property reads pass. `check_same_thread=False` removes the check, not the shared transaction (one thread's `commit()` or `rollback()` lands on the other's insert), so give each thread its own connection, guard one connection with a lock, or open one per request in a FastAPI dependency; `threadsafe_sqlite.py` classifies the message and packages all three. |

## Recorded with

All figures were produced on the Linux VM described at the top. Each version below was checked
against the installed binary or package on the measurement host and against its upstream release
data; the pins live in each playbook's `playbook.yaml` and `requirements.txt`.

| Component | Version | Playbook |
|---|---|---|
| CPython | 3.12.16 | all |
| CPython | 3.14.10 (standalone build installed with `uv` on the same host) | RuntimeError no current event loop (comparison column and thread names) |
| glibc | 2.41 | all |
| Linux kernel | 6.12.118 (host build string `6.12.118-guest-1.2`) | all except thread limits, Content-Encoding, CLOSE_WAIT, ModuleNotFoundError, 431 header limits, JSONDecodeError |
| Linux kernel | 6.12.123 (host build string `6.12.123-guest-1.2`) | thread limits, Content-Encoding, CLOSE_WAIT, ModuleNotFoundError, 431 header limits, JSONDecodeError, SQLite readonly database, RecursionError C limit, executor shutdown, PermissionError errno 1 EPERM, SSL WRONG_VERSION_NUMBER, asyncio CancelledError, MemoryError RAM or RLIMIT_DATA, ERR_TOO_MANY_REDIRECTS hop limit, ImportError cannot import name, ENOENT errno 2, offset-naive/aware datetime, dictionary changed size during iteration, sqlite3 UNIQUE constraint failed, ssl.SSLWantReadError, RuntimeError no current event loop, 407 Proxy Authentication Required, sqlite3.ProgrammingError thread guard |
| SQLite | 3.46.1 (Python sqlite3 module, stdlib) | SQLite readonly database, offset-naive/aware datetime, sqlite3 UNIQUE constraint failed, sqlite3.ProgrammingError thread guard |
| pytest | 8.3.4 | all |
| numpy | 2.5.4 (OpenBLAS wheel, default 4 threads on 4 CPUs) | MemoryError RAM or RLIMIT_DATA |
| pandas | 3.1.1 | offset-naive/aware datetime |
| requests | 2.34.2 | HTTP truncation, Content-Encoding, JSONDecodeError, SSL WRONG_VERSION_NUMBER, ERR_TOO_MANY_REDIRECTS hop limit, 407 Proxy Authentication Required |
| urllib3 | 2.8.0 | HTTP truncation, Content-Encoding, SSL WRONG_VERSION_NUMBER, 407 Proxy Authentication Required |
| httpx | 0.28.1 | HTTP truncation, Content-Encoding, 431 header limits, JSONDecodeError, SSL WRONG_VERSION_NUMBER, ERR_TOO_MANY_REDIRECTS hop limit, 407 Proxy Authentication Required, sqlite3.ProgrammingError thread guard |
| h11 | 0.16.0 | HTTP truncation, WebSocket, Content-Encoding, 431 header limits |
| aiohttp | 3.14.5 | HTTP truncation, WebSocket, Content-Encoding, 431 header limits, 413 body limits, ERR_TOO_MANY_REDIRECTS hop limit, 407 Proxy Authentication Required |
| aiosqlite | 0.22.1 | sqlite3.ProgrammingError thread guard |
| httptools | 0.9.0 | 431 header limits |
| starlette | 1.10.0 | 431 header limits, JSONDecodeError, 413 body limits |
| pydantic | 2.14.3 | JSONDecodeError |
| websockets | 17.4 | WebSocket |
| nginx source | `release-1.27.3` decision table (Python model, no nginx binary) | nginx 499/408 |
| nginx source | `release-1.27.0` source line ranges (emulated 497/400 page bytes, no nginx binary) | SSL WRONG_VERSION_NUMBER |
| nginx | 1.26.3 binary (gzip on, gzip_proxied any, loopback) | Content-Encoding, 413 body limits |
| brotli (Python) | 1.2.1 | Content-Encoding codec probe |
| zstandard (Python) | 0.26.0 | Content-Encoding codec probe |
| backports.zstd | 1.9.0 | Content-Encoding codec probe |
| PostgreSQL | 16.2 | PostgreSQL 53300, PostgreSQL deadlock, asyncpg connection |
| asyncpg | 0.32.0 | PostgreSQL 53300, PostgreSQL deadlock, asyncpg connection |
| pgserver | 0.1.4 | PostgreSQL deadlock and asyncpg connection live tests |
| `/bin/dash`, bash | dash, 5.2.37 | Linux exits |
| GNU coreutils `timeout` | 9.7 | Linux exits |
| Gunicorn | 27.0.1 | Gunicorn timeout, CLOSE_WAIT, 431 header limits, JSONDecodeError, 413 body limits |
| uvicorn | 0.54.0 | Gunicorn timeout, CLOSE_WAIT, 431 header limits, JSONDecodeError, 413 body limits, sqlite3.ProgrammingError thread guard |
| FastAPI | 0.162.7 | CLOSE_WAIT framework cells, JSONDecodeError, 413 body limits, sqlite3.ProgrammingError thread guard |
| Flask | 3.1.3 | CLOSE_WAIT framework cells, JSONDecodeError |
| Redis | 6.2.14 (redislite 6.2.912183 wheel binary) | Redis OOM |
| redis-py | 8.1.0 | Redis OOM |
| OpenSSL | 3.5.7 (Python `ssl` module and CLI) | TLS alert 40 |
| curl | 8.14.1 | curl exit codes, Content-Encoding, 431 header limits, 413 body limits, SSL WRONG_VERSION_NUMBER, ERR_TOO_MANY_REDIRECTS hop limit, 407 Proxy Authentication Required |
| OpenSSL | 3.5.10 (Python `ssl` module, openssl CLI, curl build) | SSL WRONG_VERSION_NUMBER, ssl.SSLWantReadError, 407 Proxy Authentication Required |
| Chromium | 159.0.8154.6 (headless via Playwright 1.65.3) | ERR_TOO_MANY_REDIRECTS hop limit |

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
| [pthread_create thread limits](playbooks/linux/pthread-create-failed-rlimit-nproc-rlimit-as-or-threads-max/) | 38 | 8 | 46 |
| [Content-Encoding gzip](playbooks/http/contentdecodingerror-when-the-gzip-header-and-the-body-disagree/) | 38 | 9 | 47 |
| [CLOSE_WAIT sockets](playbooks/linux/too-many-close-wait-sockets-the-side-that-never-called-close/) | 29 | 5 | 34 |
| [ModuleNotFoundError script root](playbooks/python/modulenotfounderror-script-folder-is-not-the-project-root/) | 29 | 4 | 33 |
| [431 header limits](playbooks/http/431-request-header-fields-too-large-gunicorn-uvicorn-aiohttp/) | 36 | 3 | 39 |
| [JSONDecodeError Expecting value](playbooks/http/jsondecodeerror-expecting-value-line-1-column-1-char-0/) | 37 | 5 | 42 |
| [SQLite readonly database](playbooks/data/sqlite3-operationalerror-attempt-to-write-a-readonly-database/) | 52 | 12 | 64 |
| [RecursionError C limit](playbooks/python/recursionerror-maximum-recursion-depth-exceeded-c-limit/) | 59 | 21 | 80 |
| [executor shutdown](playbooks/python/runtimeerror-cannot-schedule-new-futures-after-interpreter-shutdown/) | 39 | 9 | 48 |
| [413 Request Entity Too Large](playbooks/http/413-request-entity-too-large-nginx-content-length-chunks/) | 22 | 4 | 26 |
| [asyncpg: another operation in progress](playbooks/python/asyncpg-cannot-perform-operation-another-operation-is-in-progress/) | 31 | 10 | 41 |
| [PermissionError errno 1 EPERM](playbooks/linux/permissionerror-errno-1-operation-not-permitted-eperm-not-eacces/) | 22 | 3 | 25 |
| [SSL WRONG_VERSION_NUMBER](playbooks/tls/ssl-wrong-version-number-https-to-plain-text-port/) | 21 | 2 | 23 |
| [asyncio CancelledError](playbooks/python/asyncio-cancellederror-where-it-lands-and-the-except-that-hides-it/) | 30 | 8 | 38 |
| [MemoryError RAM or RLIMIT_DATA](playbooks/linux/memoryerror-unable-to-allocate-ram-or-rlimit-data/) | 30 | 2 | 32 |
| [ERR_TOO_MANY_REDIRECTS hop limit](playbooks/http/err-too-many-redirects-10-20-30-50-hops-which-client-stops/) | 75 | 6 | 81 |
| [ImportError cannot import name](playbooks/python/importerror-cannot-import-name-partial-module-cycle-or-shadow/) | 95 | 7 | 102 |
| [ENOENT errno 2](playbooks/linux/enoent-errno-2-no-such-file-or-directory-which-name-is-missing/) | 68 | 6 | 74 |
| [offset-naive and offset-aware datetimes](playbooks/python/cant-compare-offset-naive-and-offset-aware-datetimes-utcnow/) | 58 | 9 | 67 |
| [dictionary changed size during iteration](playbooks/python/runtimeerror-dictionary-changed-size-during-iteration-threads-copy/) | 60 | 9 | 69 |
| [sqlite3 UNIQUE constraint failed](playbooks/python/sqlite3-integrityerror-unique-constraint-failed-conflict-clauses/) | 67 | 0 | 67 |
| [ssl.SSLWantReadError](playbooks/python/ssl-sslwantreaderror-the-operation-did-not-complete-wait-on-what/) | 20 | 28 | 48 |
| [RuntimeError no current event loop](playbooks/python/runtimeerror-no-current-event-loop-in-thread-mainthread/) | 15 | 34 | 49 |
| [407 Proxy Authentication Required](playbooks/http/407-proxy-authentication-required-connect-credentials-no-proxy/) | 17 | 50 | 67 |
| [sqlite3.ProgrammingError thread guard](playbooks/python/sqlite3-programmingerror-sqlite-objects-created-in-a-thread/) | 19 | 28 | 47 |
| **Total** | **1684** | **357** | **2041** |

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
- Thread limits: 8 tests re-run six recorded cells in fresh worker processes that lower their own
  RLIMIT_NPROC, RLIMIT_AS or thread stack size (no root, no network).
- Content-Encoding: 9 tests start the loopback wire server and call requests, urllib3, httpx,
  aiohttp, urllib.request and the installed curl against nine cells.
- CLOSE_WAIT: 5 tests re-run five recorded cells on loopback and read both endpoints from
  `/proc/net/tcp`.
- ModuleNotFoundError: 4 tests start child interpreters on a fresh fixture project: a script
  launch fails, `-m` from the root imports, `-P -m` fails, and the quick fix makes the script
  import.
- 431 header limits: 3 tests start gunicorn 27.0.1, aiohttp 3.14.5 and http.server on loopback
  and re-search one boundary each.
- JSONDecodeError: 5 tests start a loopback HTTP server and call httpx 0.28.1 and requests
  2.34.2 against five recorded responses (HTML 502, BOM, latin-1, UTF-16, empty 200).
- SQLite readonly database: 12 tests chmod real files and spawn child processes to re-run the
  recorded boundaries: 0444 file 8, 0555 directory 1544, WAL directory without `-shm` 1544,
  unlinked file 1032, a fix needs a new connection, `immutable=1`, a synced hot journal 776
  (writer killed after the magic), busy snapshot 517, read-only WAL sidecars and the write probe.
- RecursionError C limit: 21 tests spawn child Python interpreters and raise or lower their own
  thread stack size to re-run the recorded boundaries (Python limits, C limits, the 64 KiB
  SIGSEGV, `ulimit -s 512`, suffix-less `__lt__` and `__getattr__`, `sorted(key=...)`), and
  check the CLI outputs.
- Executor shutdown: 9 tests spawn child interpreters to re-run the six shutdown paths
  (explicit shutdown, atexit, asyncio, ProcessPoolExecutor, daemon and non-daemon threads) and
  the two quick-fix snippets.
- 413 body limits: 4 tests start an aiohttp 3.14.5 server on loopback, run the two quick-fix
  snippet scripts (client_max_size 1024 and 2048) and start nginx 1.26.3 when the binary named
  in probes/common.py exists (skipped otherwise) to re-run the 1 MiB boundary.
- asyncpg connection: 10 tests start a private PostgreSQL 16.2 cluster with pgserver 0.1.4 to
  re-run the guard on one Connection, the timeout inside a transaction, the release-while-busy
  path, the pool proxy lock and its unchained query error, the cancel wait and the four
  source-only texts; without PostgreSQL server binaries they are skipped and the 31 replay
  checks still pass.
- PermissionError errno 1 EPERM: 3 tests spawn child interpreters to run the eperm.py CLI
  (plain text, JSON, and a synthetic status file with a capability already in CapEff or absent
  from CapBnd); nothing opens a socket or needs root.
- SSL WRONG_VERSION_NUMBER: 2 tests spawn child interpreters to run the wvn.py CLI (the four
  samples, a Python log line, the curl error line from the record and a JSON dictionary);
  nothing opens a socket, needs root or reads a certificate.
- asyncio CancelledError: 8 live tests run the cancelscope.py CLI and the two quick-fix scripts
  in child interpreters, run real tasks through from_task() and the three-line gather loop,
  and re-run two groups of cancellation cells in forked child processes (Linux only, no
  network).
- MemoryError: 2 tests re-search three ceiling cells in fresh child processes (bytearray and
  np.zeros under RLIMIT_DATA 512 MiB, mmap MAP_PRIVATE under RLIMIT_AS 512 MiB, the numpy cell
  with OPENBLAS_NUM_THREADS=1) and re-run four boundary cells in forked children (mmap private
  and shared 512 MiB, RLIMIT_RSS 64 MiB with 512 MiB touched, np.ones float32 1 GiB).
- ERR_TOO_MANY_REDIRECTS hop limit: 6 tests start the loopback chain server of
  `probes/lab.py` and call requests 2.34.2 and urllib against 30 and 31 hops, a custom
  `max_redirects = 5`, the urllib cap (10/11) and two-URL loop (9 requests), the POST method
  matrix on 301/302/303/307/308 and Authorization across two ports.
- ImportError cannot import name: 7 tests write recorded layouts to fresh temporary folders and
  re-run them with the runner's CPython 3.12 (the from-cycle pair names the module loaded
  first, the plain cycle prints `A B`, `attr_cycle` raises the partial-module AttributeError,
  the `random.py` shadow has no hint, the `email.py` shadow gives `email.parser` with no path,
  the deferred fix prints `A->B`, `bottom_fix` passes under `import a` and fails as
  `python a.py`, and the `TYPE_CHECKING` and `__getattr__` fixes print `A` and `2 1`).
- ENOENT errno 2: 6 tests write fresh fixtures in temporary folders and re-run the recorded
  rules with the runner's CPython 3.12 (a missing file and a broken symlink raise errno 2
  with the name on the exception, the quick-fix snippet switches from exit 1 to exit 0, the
  Unicode helper opens an NFD entry and raises `FileNotFoundError` with errno 2 and the full
  path, a CRLF env shebang exits 127, and `diagnose()` and the CLI answer for the string
  cases).
- offset-naive and offset-aware datetimes: 9 tests run `tz_driver.py` under TZ=Asia/Seoul and
  TZ=Europe/London, the quick-fix snippets before and after, the tzguard.py CLI rows, a child
  interpreter for the default sqlite3 converter, safe_sqlite.py, strptime and fromisoformat,
  and a DST fold pair through `diagnose()` and `compare()`.
- dictionary changed size during iteration: 9 tests re-run the title message on add and
  delete, the keys-changed message after a same-size swap, a five-item set swap under
  PYTHONHASHSEED=0, the OrderedDict, deque and set messages, a list delete, the quick-fix
  snippets, six recorded cells through `mutate_driver.py` in fresh child interpreters,
  dictloop.py's snapshot helpers, and `LockedDict.swap()` overwriting an existing key.
- ssl.SSLWantReadError: 28 tests open loopback TLS pairs and `socketpair`s with a
  throwaway self-signed certificate (written by `sandbox/mkcert.py`'s `ensure_cert()`
  with the `openssl` binary when `cert/` is absent) and re-run the module's checks on
  real sockets: classify/is_want helpers, the direction wait, `pending()` and
  `readable()`, a non-blocking handshake and its timeout, `wrap_nonblocking()`,
  `recv_some`/`recv_exact`, `unwrap()`, `send_all()` and its `TimeoutError`, the three
  recipes, a 200-round-trip echo, and the `snippet_select.py` `recv_wait()` deadline.
- RuntimeError no current event loop: 34 module tests drive `sandbox/loopguard.py` on real
  loops and threads (`asyncio.run`, `Runner`, `run_in_thread`, `thread_loop` cancelling a
  pending task, `run_sequential`, `shutdown`, `cancel_pending`); no network or child
  process is needed.
- 407 Proxy Authentication Required: 50 module tests call `sandbox/proxyguard.py` with
  exception objects built from the installed requests, httpx and aiohttp packages, check
  the status and curl classifiers (the status passed as text included), the URL helpers
  and the environment resolver; no socket is opened and no child process is started.
- sqlite3.ProgrammingError thread guard: 28 module tests drive `sandbox/threadsafe_sqlite.py`
  on temporary SQLite files and real threads (the guard message and classifiers,
  `ThreadLocalConnection`, `LockedConnection`, nested savepoints, a failed outermost commit
  rolling back, the inner-conflict error keeping `UNIQUE constraint failed`, the
  `autocommit=True` rejection and the 200-thread connection release); no socket is opened
  and no server is started.

`.github/workflows/tests.yml` discovers every `playbooks/*/*/` directory that has a `tests/`
folder and runs each one as its own matrix job on every push and pull request: all 37 playbooks
today (nginx 499 vs 408, HTTP truncation, WebSocket 1006, PostgreSQL 53300, PostgreSQL deadlock,
curl exit codes, Linux exits, pthread_create thread limits, Content-Encoding gzip, asyncio task
exception, UnicodeDecodeError, Gunicorn timeout, Redis OOM, TLS alert 40, CLOSE_WAIT sockets,
ModuleNotFoundError script root, 431 header limits, JSONDecodeError Expecting value, SQLite
readonly database, RecursionError C limit, executor shutdown, 413 Request Entity Too Large,
asyncpg: another operation in progress, PermissionError errno 1 EPERM, SSL WRONG_VERSION_NUMBER,
asyncio CancelledError, MemoryError RAM or RLIMIT_DATA, ERR_TOO_MANY_REDIRECTS hop limit,
ImportError cannot import name, ENOENT errno 2, offset-naive and offset-aware datetimes,
dictionary changed size during iteration, the sqlite3 UNIQUE constraint, the
ssl.SSLWantReadError, the RuntimeError no current event loop, the 407 Proxy Authentication
Required and the sqlite3.ProgrammingError thread guard) on
Python 3.12. A new playbook with a `tests/` folder joins the matrix without editing the
workflow. The same 37 run locally via
`./run_all.sh`:

    ./run_all.sh                 # create .venv, install the pinned requirements, run all 37 playbooks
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
pytest, with the test-only certificates in `certs/` (generated by `certs/generate.sh`, never used in
production; see `certs/README.md`). The Gunicorn timeout
playbook pins `gunicorn==27.0.1`, `uvicorn==0.54.0` and `pytest==8.3.4`. The PostgreSQL deadlock
playbook pins `asyncpg==0.32.0`, `pgserver==0.1.4` and `pytest==8.3.4`. The asyncio task
exception playbook needs only pytest and runs on the standard library. The curl exit code
playbook needs only pytest, the installed `curl` (8.14.1 for the recorded codes) and `openssl`
for its live loopback cells; its test-only certificates are in `probes/certs/` (generated by
`probes/curlcase.py`'s `ensure_cert()`, never used in production). The thread limit playbook
needs only pytest: its tests replay the recorded cells and quotations and re-run six light cells
in fresh worker processes as the current user, lowering only their own limits. The Content-Encoding
playbook pins requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0, aiohttp 3.14.5 and pytest
8.3.4; its live cells start the loopback wire server and call the installed curl. The CLOSE_WAIT
playbook needs only pytest: its tests replay the recorded cells, quotations and table rows and
re-run five light cells over loopback while reading `/proc/net/tcp`. The ModuleNotFoundError
playbook needs only pytest: its tests replay the recorded cells, quotations and table rows and
start four child interpreters on a fresh fixture project. The 431 header limits playbook pins
gunicorn 27.0.1, uvicorn 0.54.0, aiohttp 3.14.5, h11 0.16.0, httptools 0.9.0, starlette 1.10.0,
httpx 0.28.1 and pytest 8.3.4; its 39 checks are 36 replay tests and 3 live cells that start a
loopback gunicorn, aiohttp and http.server. The JSONDecodeError playbook pins httpx 0.28.1, requests 2.34.2, fastapi 0.162.7, starlette
1.10.0, pydantic 2.14.3, flask 3.1.3, uvicorn 0.54.0, gunicorn 27.0.1 and pytest 8.3.4; its 42
checks are 37 replay tests and 5 live cells that call httpx and requests against a loopback HTTP
server. The SQLite readonly database playbook needs only pytest: its 64 checks are 52 replay
tests and 12 live cells that chmod real files in a temporary directory and spawn child processes
to rebuild a synced hot journal (the writer is killed after the magic reaches disk). The
RecursionError C limit playbook needs only pytest: its 80 checks are 59 replay tests and 21 live
cells that spawn child processes to re-run the boundary of each limit or stack size. The 413
Request Entity Too Large playbook pins aiohttp 3.14.5 and pytest 8.3.4; its 26 checks are 22
replay tests and 4 live cells that start an aiohttp server, run the two quick-fix snippet
scripts and start nginx 1.26.3 for one boundary when that binary is present. The asyncpg
connection playbook pins asyncpg 0.32.0, pgserver 0.1.4 and pytest 8.3.4; its 41 checks are 31
replay tests and 10 live cells that start a private PostgreSQL 16.2 cluster (skipped when no
PostgreSQL server binaries are found). The PermissionError errno 1 EPERM playbook needs only
pytest and runs on the standard library: its 25 checks are 22 replay tests and 3 live cells that
run the eperm.py CLI in child interpreters on a synthetic status text shaped like the measured
host (uid 1000, CapEff 0, 41 CapBnd bits, Seccomp 2, NoNewPrivs 1), so they need no root, no
capability and no VM that matches. Its probes, not run in CI, need Linux x86-64 with /proc and a
uid that is not 0. The SSL WRONG_VERSION_NUMBER playbook needs only pytest and runs on the
standard library: its 23 checks are 21 replay tests and 2 live cells that run the wvn.py CLI in
child interpreters on the recorded Python and curl error lines; its probes, not run in CI, need
Linux x86-64 with OpenSSL 3.x, curl and openssl on PATH, and requests and httpx for the client
matrix. The asyncio CancelledError playbook needs only pytest and runs on the standard library:
its 38 checks are 30 replay tests and 8 live tests that run the cancelscope.py CLI and the two
quick-fix scripts in child interpreters, run real tasks through from_task() and the gather
loop, and re-run two groups of cancellation cells in forked child processes; its probes, not
run in CI, need Linux x86-64 and CPython 3.12. The MemoryError RAM or RLIMIT_DATA playbook pins
numpy 2.5.4 and pytest 8.3.4; its 32 checks are 30 replay tests and 2 live tests that re-search
three ceiling cells in fresh child processes and re-run four boundary cells in forked children;
its probes, not run in CI, need Linux x86-64 with /proc, a shell whose RLIMIT_DATA is 2 GiB and
four CPUs (the numpy import gap is the OpenBLAS thread pool of this wheel at its default). The
ERR_TOO_MANY_REDIRECTS hop-limit playbook pins requests 2.34.2 and pytest 8.3.4; its 81 checks
are 75 replay tests and 6 live tests that start a loopback chain server and re-run the requests
cap (30/31), a custom `max_redirects = 5`, the urllib cap and two-URL loop, the POST method
matrix and Authorization across two ports; its probes, not run in CI, need Linux x86-64 with
CPython 3.12, requests 2.34.2, httpx 0.28.1, aiohttp 3.14.5, curl 8.14.1 and Playwright with
Chromium 159 for the browser cache cells. The ImportError cannot import name playbook needs only
pytest and runs on the standard library: its 102 checks are 95 replay tests and 7 live tests
that write recorded layouts to fresh temporary folders and re-run them with the runner's
CPython 3.12; its probes, not run in CI, need Linux x86-64 with CPython 3.12.16 and the saved
sources under `sources/docs/` and `sources/src/`. The ENOENT errno 2 playbook needs only
pytest and runs on the standard library: its 74 checks are 68 replay checks and 6 live tests
that write fresh fixtures in temporary folders and re-run the recorded rules with the
runner's CPython 3.12; its probes, not run in CI, need Linux x86-64 with CPython 3.12.16,
`/usr/bin/env`, GNU ls and the saved sources under `sources/docs/` and `sources/src/`.

The offset-naive and offset-aware datetime playbook needs only pytest and runs on the
standard library: its 67 checks are 58 replay checks and 9 live tests that run the tz driver
under two TZ values, the quick-fix snippets, the tzguard.py CLI and a sqlite3 round trip in
child interpreters; its probes, not run in CI, need Linux x86-64 with CPython 3.12.16, tzdata
and pandas 3.1.1 for the ecosystem probe.

The dictionary changed size during iteration playbook needs only pytest and runs on the
standard library: its 69 checks are 60 replay checks and 9 live tests that re-run the title
message, the keys-changed message, a set swap, a list delete and six recorded cells through
mutate_driver.py in child interpreters, plus the quick-fix snippets, dictloop.py's helpers
and LockedDict.swap(); its probes, not run in CI, need Linux x86-64 with CPython 3.12.16 and
the saved sources under `sources/docs/` and `sources/src/`.

The sqlite3 UNIQUE constraint failed playbook needs only pytest and runs on the standard
library: its 67 checks are 20 replay checks and 47 module checks against sqliteconflict.py
and recipes.py on in-memory databases; its probes, not run in CI, need Linux x86-64 with
CPython 3.12.16 and SQLite 3.46.1 and the saved sources under `sources/docs/` and
`sources/src/` (its WordPress REST probe is not shipped; the recorded JSON it wrote is).

The ssl.SSLWantReadError playbook needs only pytest, the standard library and the `openssl`
binary (used once to generate a throwaway self-signed certificate under `cert/` when it is
missing): its 48 checks are 20 replay checks and 28 module checks over loopback TLS pairs
and `socketpair`s; its probes, not run in CI, need Linux x86-64 with CPython 3.12.16 and
OpenSSL 3.5.10 and the saved sources under `sources/docs/` and `sources/src/` (its WordPress
REST probe is not shipped; the recorded JSON it wrote is).

The RuntimeError no current event loop playbook needs only pytest and runs on the standard
library: its 49 checks are 15 replay checks and 34 module checks against loopguard.py on
real loops and threads; its probes, not run in CI, need Linux x86-64 with CPython 3.12.16,
a standalone CPython 3.14.10 under `.pythons/` for the comparison and thread-name probes,
and the saved sources under `sources/docs/`, `sources/docs314/`, `sources/src/` and
`sources/src314/` (its WordPress REST probe is not shipped; the recorded JSON it wrote is).

The 407 Proxy Authentication Required playbook pins requests 2.34.2, urllib3 2.8.0, httpx
0.28.1, aiohttp 3.14.5 and pytest 8.3.4: its 67 checks are 17 replay checks and 50 module
checks against proxyguard.py with those client packages installed; its probes, not run in
CI, need Linux x86-64 with CPython 3.12.16, requests 2.34.2, httpx 0.28.1, aiohttp 3.14.5 and
curl 8.14.1, loopback only, and the saved sources under `sources/docs/` and `sources/src/`
(its WordPress posts-listing probe is not shipped; the recorded JSON it wrote is).

The sqlite3.ProgrammingError thread guard playbook needs only pytest and runs on the standard
library: its 47 checks are 19 replay checks and 28 module checks against threadsafe_sqlite.py
on temporary SQLite files and real threads; its probes, not run in CI, need Linux x86-64 with
CPython 3.12.16, SQLite 3.46.1, FastAPI 0.162.7, uvicorn 0.54.0, httpx 0.28.1 and aiosqlite
0.22.1, loopback only, and the saved sources under `sources/docs/` and `sources/src/` (its
WordPress posts-listing probe is not shipped; the recorded JSON it wrote is).

## Layout

    run_all.sh          run all 37 playbooks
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
the MIT license; see [THIRD_PARTY.md](THIRD_PARTY.md). The certificates under `certs/` and
`probes/certs/` are test-only, generated locally by `certs/generate.sh` (TLS) and
`probes/curlcase.py` (curl), and never used in production; see
`playbooks/tls/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/certs/README.md`.
