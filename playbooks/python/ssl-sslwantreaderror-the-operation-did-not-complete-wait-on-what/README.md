# ssl.SSLWantReadError: The operation did not complete — wait on what?

A non-blocking TLS socket, or one wrapped with `do_handshake_on_connect=False`, raises
`ssl.SSLWantReadError: The operation did not complete (read) (_ssl.c:2581)` when OpenSSL
has no decrypted data yet. On CPython 3.12.16 with OpenSSL 3.5.10 (one Linux host,
loopback TCP and `socketpair`), a non-blocking handshake raised it once for a TLS 1.3
client and twice for the server, twice per side for TLS 1.2, and never raised
`SSLWantWriteError`; the blocking handshake raised neither (0 in all 4 blocking cells).
After `recv(1)` of a 100-byte record, 99 decrypted bytes sat inside OpenSSL while
`select()` reported nothing readable for the full 50.1 ms timeout. A fresh TLS 1.3 socket
reads as readable because of session tickets (2 `SSLWantReadError` events right after the
handshake, 1 when the loop looks 50 ms later) and TLS 1.2 gives 0. `send()` accepted
2,621,440 bytes before `SSLWantWriteError`; after that error a same-length retry with a
new buffer returned 16,384 and sent the old 16,384 bytes. If `sslwant.send_all()` raises
`TimeoutError`, close the connection: a later same-length `send()` returned 2,637,824 and
the peer received the old 16,384 bytes of the timed-out payload and 0 new bytes.
`sandbox/sslwant.py` is the wait-and-retry module (nine helpers plus three deadline
helpers), `sandbox/recipes.py` adds three recipes, and 48 pytest checks hold the records.
Changing line 52 of the 57-line Quick fix from `ss.setblocking(False)` to
`ss.settimeout(1.0)` takes it from exit 1 to exit 0 in 5 of 5 runs.

Article: <https://techbobby.com/ssl-sslwantreaderror-the-operation-did-not-complete-wait-on-what/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    48 passed

CPython 3.12 with pytest 8.3.4, standard library only; nothing needs the network. The 48
checks are 20 replay checks (`tests/test_records.py`) that compare the recorded JSON under
`results/` with the figures the article prints, and 28 module checks
(`tests/test_sslwant.py`) that exercise `sandbox/sslwant.py`, `sandbox/recipes.py` and the
`snippet_select.py` retry helper over loopback TLS pairs and `socketpair`. The live tests
wrap a throwaway self-signed P-256 certificate; `tests/conftest.py` calls
`sandbox/mkcert.py`'s `ensure_cert()`, which runs the `openssl` binary on first use to
create `cert/c.pem` and `cert/k.pem` (test-only, never used outside the loopback pair).
`sandbox/sslwant.py` is also run by `probes/08_module.py` as 26 function checks, five
times each in a fresh interpreter; those 26 probe checks and the 48 pytest checks are
different sets. The probes under `probes/` are the harness that produced the records and
are not run in CI. `probes/10_preexisting.py` is not shipped here because it calls the
blog's REST API with a credential; its record `results/10_preexisting.json` is shipped
because a test reads it.

## Expected output

    $ python3 sandbox/snippet_before.py
    ssl.SSLWantReadError: The operation did not complete (read) (_ssl.c:2581)
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    reply: pong:hello
    $ echo $?
    0

The Before script sets `ss.setblocking(False)` and calls `ss.recv(64)`; the After script
changes that line (line 52 of 57) to `ss.settimeout(1.0)` and waits in the kernel.
`sandbox/snippet_before_ready.py` keeps the Before line but has the peer send first and
exits 0: the exception depends on whether the bytes have arrived, not on the line.
`sandbox/snippet_select.py` keeps the socket non-blocking and wraps `recv()` in
`recv_wait(ss, timeout=1.0)`: it calls `recv()` first, takes the wait direction from the
exception (`SSLWantReadError` read, `SSLWantWriteError` write), computes one
`deadline = time.monotonic() + timeout` and passes `left = max(0, deadline -
time.monotonic())` to `select()`. `sandbox/snippet_poll.py` does the same with
`PollSelector`. All three layouts exit 0 and print `reply: pong:hello` in 5 of 5 runs;
`results/06_quickfix.json` holds all five layouts.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_handshake.json`) | 4 handshake scenarios x 5 fresh interpreters = 20 | 4 of 4 cells identical: TLS 1.3 client `want_read → done` (1), server `want_read → want_read → done` (2); TLS 1.2 both sides 2; `SSLWantWriteError` 0; blocking handshake `done` once, 0 WantRead |
| Experiment B (`results/03_io.json`) | 8 I/O scenarios x 5 fresh interpreters = 40 | 8 of 8 identical: empty `recv` SSLWantReadError errno 2; `settimeout(0.0)` the same; `settimeout(0.05)` TimeoutError after 50.5 ms; `send(16384)` SSLWantWriteError errno 3 after 2,621,440 bytes in 160 calls; close_notify EOF; ragged EOF suppressed `b''` by default, SSLEOFError errno 8 with `suppress_ragged_eofs=False`; `unwrap()` WantRead (_ssl.c:2707) then SSLSocket |
| Experiment C (`results/04_pending.json`) | 5 pending/direction cases x 5 fresh interpreters = 25 | 5 of 5 identical: after `recv(1)` of a 100-byte record pending 99 (400 → 399, 1,000 → 999) with `select()` blind for 50.1 ms; two 100-byte records readable at once and returned as 99 then 100 bytes in 2 calls; wrong direction waited 250.3 ms and resending the same 16,384 bytes went through |
| Experiment D (`results/05_cost.json`) | 5 methods x 5 timed repeats in fresh interpreters = 25 | `recv()` raising SSLWantReadError 1.880 µs a call (100,000 calls = 187.963 ms), `select.select` 0.767 µs, SelectSelector 1.275 µs, PollSelector 0.576 µs, EpollSelector 0.640 µs per zero-timeout call |
| 500 ms wait (`results/15_wait_cost.json`) | 3 methods x 5 fresh interpreters = 15, one 500 ms wait on an idle TLS 1.3 socket after draining tickets | busy `recv()` loop 265,357 failed calls, 499.422 ms CPU (498.764–499.532); `select.select(0.5)` 0.085 ms CPU (500.6 ms wall); `PollSelector.select(0.5)` 0.146 ms CPU |
| Session ticket (`results/13_session_ticket.json`) | 3 pairs x 5 fresh interpreters = 15, nothing sent after the handshake | TLS 1.3 (default `num_tickets` 2): readable at once, `recv()` raises SSLWantReadError 2 times per run then 150.2 ms quiet, direct `recv()` SSLWantReadError, next two bytes arrive; TLS 1.3 `num_tickets = 0` and TLS 1.2: 0 events, not readable |
| Ticket timing (`results/18_ticket_timing.json`) | 2 views of the same TLS 1.3 pair x 5 fresh interpreters = 10 | counted right after the handshake: 2 events per run; counted 50 ms later: 1 per run (so 1 to 2 per run); idle wait 150.3 ms; direct `recv()` SSLWantReadError in both |
| Retry content (`results/14_retry_content.json`) | 4 buffers x 5 fresh interpreters = 20, after SSLWantWriteError | short 1,000-byte buffer: `[SSL: BAD_LENGTH] bad length (_ssl.c:2428)`, 0 bytes more; same-length 16,384 new buffer: returned 16,384, peer got old `b'a'` 16,384 and new 0; 24,576 longer buffer: returned 24,576, old 16,384 then the last 8,192 new bytes; exact same bytes: delivered as meant |
| Send timeout (`results/16_send_timeout.json`) | 2 retry lengths x 5 fresh interpreters = 10, after `send_all()` TimeoutError | `send_all(b'Q' * 2,637,824, timeout=0.1)` raised TimeoutError at median 101.9 ms with 2,621,440 on the wire and 16,384 pending; new same-length `b'R'` returned 2,637,824 and the peer received the old 16,384 bytes of `b'Q'` and 0 new; retry of the 16,384-byte pending length raised `[SSL: BAD_LENGTH]` |
| Recv_wait timeout (`results/17_recv_wait_timeout.json`) | 2 timings x 5 fresh interpreters = 10, 129-byte TLS 1.2 record dripped 1 byte every 50 ms, `timeout=0.3` | `snippet_select.recv_wait` (one deadline): TimeoutError after 300.2 ms in 5 of 5 runs; a loop handing `select()` the full timeout every pass: returned 64 bytes after 6,425.3 ms |
| Quick fix (`results/06_quickfix.json`) | 5 layouts x 5 fresh interpreters = 25 | before exit 1 (`ssl.SSLWantReadError … (_ssl.c:2581)`, 5 of 5 identical); after exit 0 `reply: pong:hello` (5 of 5); data-already-waiting control exit 0; select_loop and poll_loop exit 0 |
| Module (`results/08_module.json`) | sslwant.py 26 function checks x 5 fresh interpreters = 130 plus five 200-round-trip echo stress runs | 26 of 26 as expected every run, 26 identical; stress 102,400 bytes each way per run, 0 errors, median 47.6 ms (46.2–50.0) |
| Edge cases (`results/09_edges.json`) | 20 cases x 5 fresh interpreters = 100 | 20 of 20 identical: class hierarchy (SSLError/OSError True, BlockingIOError False), errno 2 read / 3 write, four `_ssl.c` line numbers 1011 / 2581 / 2428 / 2707, `do_handshake_on_connect=True` on a non-blocking socket ValueError, timeout 0.05 s gives TimeoutError, ragged EOF, close_notify twice, `recv_into`, pending after `recv(1)`, unwrap after close_notify, different-length retry BAD_LENGTH |
| Partial record (`results/12_partial_record.json`) | 5 runs, a loopback proxy delivers only the first 5 bytes of the 129-byte TLS 1.2 record | select() readable, first `recv()` SSLWantReadError, after the remaining 124 bytes arrived `recv()` returned 100 bytes (`ready=True held=5 of 129 first=SSLWantReadError after=100`) |
| Sources (`results/07_sources.json`, `results/11_upstream.json`) | 17 documentation passages (Python 3.12 ssl and socket, OpenSSL SSL_get_error, select, selectors) and 8 CPython v3.12.16 source ranges | 25 of 25 verified verbatim against `sources/`; 5 of 5 files byte-identical to the live copies and 25 of 25 quotations present |

## Read an error you already have

`sandbox/sslwant.py` is one standard-library module.

- `is_want_read(exc)` and `is_want_write(exc)` test the two exception classes.
  `classify(exc)` returns `want_read`, `want_write`, `eof`, `timeout`, `ssl_error`,
  `os_error` or `other`. `pending(sock)` reads `sock.pending()`, the already-decrypted
  bytes. `readable(sock, timeout=0.0)` answers True when `pending() > 0` or the socket is
  readable; it takes the pending buffer into account, which a raw `select()` does not.
- `wait_for(sock, write=False, timeout=None)` registers the socket with
  `selectors.DefaultSelector` for one event; `wait_direction(sock, exc, timeout)` picks
  the read wait for `SSLWantReadError` and the write wait for `SSLWantWriteError`, and
  raises `ValueError` for anything else.
- `handshake(sock, timeout)` retries `do_handshake()`, `unwrap(sock, timeout)` retries
  `SSLSocket.unwrap()`, and `wrap_nonblocking(sock, context, ...)` wraps with
  `do_handshake_on_connect=False`, sets the socket non-blocking and runs `handshake()`.
- `recv_some(sock, size, timeout=None)` calls `recv()` first so pending bytes never wait,
  retries on both want exceptions and raises `TimeoutError` when the deadline passes.
  `recv_exact(sock, size, timeout=None)` loops until `size` bytes (or `EOFError`).
  `send_all(sock, data, timeout=None)` keeps its slice and offset unchanged between
  retries so a retry passes the same bytes. **If `send_all()` raises `TimeoutError`,
  close the connection: the pending write still belongs to the timed-out payload and a
  later `send()` on that socket can report success while the peer receives old bytes.**
- Three private helpers turn a timeout into one monotonic deadline: `_deadline(timeout)`,
  `_left(deadline)` (what is left, or `TimeoutError`) and `_remaining(deadline)` (what is
  left as a non-negative float, for `recv_exact()`).
- `sandbox/recipes.py` adds `request_reply(sock, payload, timeout)` (one `send_all` and
  one `recv_some`), `read_until(sock, marker, timeout, limit)` and `drain_ready(sock)`
  (returns only what is already decrypted or in the kernel).
- `sandbox/snippet_select.py` holds `recv_wait(ss, timeout=1.0)`, the smallest version of
  the same loop: one deadline, direction from the exception, `select()` for the remainder.

## What it cannot tell you

- One Linux host (kernel 6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41), one CPython
  (3.12.16), one OpenSSL (3.5.10), loopback TCP and `socketpair` with a self-signed P-256
  certificate and a client context that verified nothing (`CERT_NONE`). No real network,
  no asyncio SSL transport, no `MemoryBIO` or `SSLObject`, no renegotiation, no HTTP
  clients, no Windows or macOS, no Python 3.13.
- Five runs per cell are five runs, not a guarantee. The 2,621,440 bytes before the first
  `SSLWantWriteError` is the default send buffer on this host, not a constant. The step
  count of a handshake depends on protocol flow, cipher and buffering: a resumed session
  or another OpenSSL version can change it, so the loop must accept any number of either
  exception.
- The TLS 1.3 session-ticket count depends on when the loop looks: 2 events per run right
  after the handshake and 1 when it starts 50 ms later. TLS 1.2 was used for the
  wrong-direction and partial-record cases because TLS 1.3 post-handshake tickets made a
  read wait return at once (`results/13_session_ticket.json` measures that directly).
- The `_ssl.c` line numbers in the messages (1011, 2581, 2428, 2707) belong to this build.
  A retry after `SSLWantWriteError` or `send_all()` `TimeoutError` follows OpenSSL's
  pending-write rules on this build; the rule is the same buffer, and the connection is
  closed after a `TimeoutError`.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
