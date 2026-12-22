# Too many CLOSE_WAIT sockets: the side that never called close()

Thirteen loopback socket cells, seven runs each (91 runs), on Linux 6.12.123-guest-1.2 with glibc
2.41 and CPython 3.12.16, reading both endpoints from /proc/net/tcp 150 ms after each trigger. Six
framework cells add FastAPI 0.162.7 on uvicorn 0.54.0 and Flask 3.1.3 on a gunicorn 27.0.1 sync
worker (five runs each, 30 runs). `sandbox/closewait.py` reads /proc/net/tcp, finds the process
holding a socket inode and returns a verdict. 34 pytest checks hold the records.

## Short answer

- **CLOSE_WAIT is the side that has not called close().** In 8 of 13 cells one endpoint sat in
  CLOSE_WAIT at the snapshot: 7 with the socket inode still named by a descriptor, and 1 never
  accepted, a listen-only backlog row with inode 0. The client side is CLOSE_WAIT when the server
  closed first.
- **Each accepted CLOSE_WAIT row is an open descriptor.** 200 held sockets added 200 descriptors
  (three bulk runs, 1,200 socket pairs); closing the same sockets without reading sent RST and left
  0, and reading to EOF then closing moved the client rows to TIME_WAIT.
- **Without SO_KEEPALIVE, no sysctl expires an idle CLOSE_WAIT socket.** With it,
  tcp_keepalive_time (7,200 s by default) sets when the first probe goes out, unless the socket
  overrides it. A peer RST (`SO_LINGER(1, 0)`), a local `shutdown(SHUT_WR)` and a failed keepalive
  probe each ended the row in 7 of 7 runs while the server descriptor stayed open.
- **Orphan FIN_WAIT2 and TIME_WAIT rows do expire.** Three connections each: FIN_WAIT2 gone at
  60.79 s median (60.33 to 61.59 s), TIME_WAIT at 61.19 s (60.39 to 61.99 s), with
  `tcp_fin_timeout` 60. TIME_WAIT prints inode 0 even while its descriptor is open (3 of 3 runs),
  so `Row.held` is False for TIME_WAIT.
- **http.server and asyncio close by default, each with one shape that does not.** A handler that
  sleeps 0.5 s holds CLOSE_WAIT for the sleep; an asyncio protocol returning True from
  `eof_received()` keeps the socket until `transport.close()`.
- **uvicorn closes on EOF even mid-handler; a gunicorn sync worker holds.** uvicorn closed an idle
  keep-alive connection at 5,014.80 ms median (default `timeout_keep_alive` 5 s), leaving the
  client in CLOSE_WAIT; the gunicorn sync worker force-closes each response and released its fd at
  2,017.09 ms median.

## What it measured

13 cells in six groups: 3 client-left, 4 server-left, 2 http.server, 2 asyncio, 1 child process
and 1 listen-only backlog. All 13 gave the same endpoint states in all 7 runs. S = server row,
C = client row, `fd` = inode not 0, `0` = inode 0:

| Cell | Server | Client | After |
|---|---|---|---|
| `hold_unread` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | — |
| `hold_after_eof` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | — |
| `read_eof_then_close` | none | TIME_WAIT | — |
| `close_first` | FIN_WAIT2 (0) | CLOSE_WAIT (fd) | — |
| `shutdown_wr` | FIN_WAIT2 (fd) | CLOSE_WAIT (fd) | — |
| `reset_unread` | none | none | — |
| `reset_after_client_close` | none | none | — |
| `http_keepalive` | none | TIME_WAIT | — |
| `http_blocked_handler` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | both gone |
| `asyncio_default` | none | TIME_WAIT | — |
| `asyncio_eof_true` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | — |
| `child_exit` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | both gone after SIGTERM |
| `backlog_unaccepted` | CLOSE_WAIT (0) | FIN_WAIT2 (0) | both gone after listener close |

Timing, 7 runs each, polled every 0.2 ms; one /proc/net/tcp scan took 5.59 ms median:

| Measurement | Median | Min to max |
|---|---:|---:|
| TCP_INFO state byte to CLOSE_WAIT | 0.072 ms | 0.063 to 0.086 |
| recv() returns b'' | 0.136 ms | 0.106 to 0.192 |
| FIN_WAIT2, two bytes unread | 44.65 ms | 43.09 to 49.88 |
| FIN_WAIT2, reader blocked in recv() | 45.63 ms | 43.31 to 49.74 |
| FIN_WAIT2, FIN only | 4.52 ms | 3.32 to 6.97 |
| asyncio default transport closed | 4.72 ms | 1.82 to 6.36 |
| http.server closed | 4.54 ms | 1.69 to 6.18 |

Framework cells, 6 cells x 5 runs each:

| Cell | During: server | During: client | After |
|---|---|---|---|
| `uvicorn_keepalive` | none | TIME_WAIT | — |
| `uvicorn_slow_handler` | none | TIME_WAIT | — |
| `uvicorn_slow_sync` | none | TIME_WAIT | — |
| `uvicorn_keepalive_idle` | FIN_WAIT2 (0) | CLOSE_WAIT (fd) | — |
| `gunicorn_keepalive_held` | FIN_WAIT2 (fd) | CLOSE_WAIT (fd) | server FIN_WAIT2 (0), client CLOSE_WAIT |
| `gunicorn_slow_handler` | CLOSE_WAIT (fd) | FIN_WAIT2 (0) | both gone |

CLOSE_WAIT endings, 7 runs each (`results/10_cw_end.json`): peer RST 7 of 7 both rows gone, server
fd open, SO_ERROR 32 (EPIPE); server `shutdown(SHUT_WR)` 7 of 7 server row gone and client
TIME_WAIT, SO_ERROR 0; SO_KEEPALIVE with TCP_KEEPIDLE 1 s, TCP_KEEPINTVL 1 s and TCP_KEEPCNT 2 on
7 connections: CLOSE_WAIT at 30 s, row gone at 61.44 s median (61.44 to 61.49 s), fd open 7 of 7,
SO_ERROR EPIPE. Without SO_KEEPALIVE, section 6.2's orphan watch left the server in CLOSE_WAIT
past 61.99 s. `ss -tanp state close-wait` listed the backlog row without a process after its
netlink socket failed (`Cannot open netlink socket: Protocol not supported`); lsof was not
installed on the recorded host.

Mixed on one port, 3 runs (`results/11_mixed.json`): a listener accepted one connection and
kept it after the client sent two bytes and closed, then fifty more clients connected and
closed without `accept()`. `diagnose()` read 51 CLOSE_WAIT rows on the port — 1 held with a
visible owner, 50 with inode 0 in the accept queue — and returned `mixed`, owned 1, unowned
50, in 3 of 3 runs. Closing the held socket and the listener cleared the rows.

## Run it

    python3 -m pytest tests -q

    34 passed in 1.14s

The 34 checks are 29 replay tests (the module, every recorded cell, the timing, orphan, bulk,
inode, framework, CLOSE_WAIT-ending and mixed records, the 21 quotations and the quick-fix
module) and 5
live cells that open loopback sockets and read /proc/net/tcp. `requirements.txt` pins pytest
8.3.4 only. `probes/08_framework.py` reruns the uvicorn and gunicorn cells and needs fastapi,
uvicorn, flask and gunicorn; the matrix, records and tests do not.

    python3 probes/01_host.py         # kernel, Python, sysctls, ss
    python3 probes/02_cells.py        # all 13 cells x 7 runs
    python3 probes/02_cells.py hold_unread   # named cells only, merged into the record
    python3 probes/03_bulk.py         # 200 connections x 2 close styles x 3 runs
    python3 probes/04_timing.py       # seven timings, 7 runs each
    python3 probes/05_orphan.py       # 3 + 3 orphan connections until expiry, about 70 s
    python3 probes/06_example.py      # record probes/example_scan.py output
    python3 probes/07_inode.py        # the inode column, 3 runs
    python3 probes/08_framework.py    # uvicorn + gunicorn cells, 6 cells x 5 runs
    python3 probes/09_ipv6.py         # three AF_INET6 attempts and /proc/net/tcp6
    python3 probes/10_cw_end.py       # three CLOSE_WAIT endings, 7 runs each (~65 s)
    python3 probes/11_mixed.py        # one held + 50 unaccepted backlog rows on one port, 3 runs
    python3 probes/03_sources.py      # verify the 21 quotations (15 docs + 6 stdlib lines)
    PYTHONPATH=sandbox:probes python3 probes/example_scan.py

## Find the owner, then classify

`sandbox/closewait.py` is standard-library only. `parse_proc_net_tcp(path)` parses /proc/net/tcp
(IPv4) into `Row` records; `Row.held` is True when the inode is not 0 and the state is not
TIME_WAIT. `find_owners(inode, proc_root)` walks /proc/<pid>/fd for `socket:[inode]` and returns
(pid, command, fd); run it as root (sudo), because an ordinary user cannot read another process's
fd directory and a socket the app still holds would show as `orphan_close_wait`.
`diagnose(rows, port, proc_root)` returns the counts, owned and unowned rows, listening ports, a
note and one of five verdicts: `no_close_wait`, `app_holds_socket` (every CLOSE_WAIT row has a
visible owner), `unaccepted_backlog` (inode 0 on a port with a LISTEN socket: `accept()` has
not been called), `mixed` (owned and unowned rows on the port at once) or `orphan_close_wait`
(no owner is visible in this /proc scan: re-run with sudo first; if it is still unowned, look
for the holder in another PID namespace, such as a container).

    $ PYTHONPATH=sandbox:probes python3 probes/example_scan.py
    after client close: server=CLOSE_WAIT held=true client=FIN_WAIT2 held=false
      counts on port: CLOSE_WAIT=1 FIN_WAIT2=1 LISTEN=1
      diagnose: verdict=app_holds_socket owned=1 unowned=0
      owner: comm=python3 pid_is_self=true fd_matches_inode=true
    after server close: server=none client=TIME_WAIT held=false
      counts on port: LISTEN=1 TIME_WAIT=1
      diagnose: verdict=no_close_wait owned=0 unowned=0
    in the listen backlog (accept not called): server=CLOSE_WAIT held=false client=FIN_WAIT2 held=false
      counts on port: CLOSE_WAIT=1 FIN_WAIT2=1 LISTEN=1
      diagnose: verdict=unaccepted_backlog owned=0 unowned=1

`sandbox/quickfix.py` is the seven-line wrapper the handler should follow: read until `recv()`
returns `b''` and close in `finally`, so a normal return, an exception and an early exit all reach
the close.

    def serve(conn, handle):
        """Read until the peer closes, then close the socket however the loop ends."""
        try:
            while chunk := conn.recv(65536):
                handle(chunk)
        finally:
            conn.close()

## What it cannot tell you

- **One host, one kernel, one CPython.** Linux 6.12.123-guest-1.2 (x86_64), glibc 2.41, CPython
  3.12.16, 4 CPUs, loopback IPv4 only. This container has no AF_INET6 (3 attempts raised OSError(97)
  EAFNOSUPPORT) and no /proc/net/tcp6, so IPv6 is unmeasured and `closewait.py` reads /proc/net/tcp
  only.
- **Not run:** TLS, HTTP/2, NAT or conntrack timeouts, nginx or any reverse proxy (not installed;
  its framework row is unmeasured) and gunicorn worker classes other than sync.
- **The delayed-ACK contrast is a timing difference, not the kernel timer.** FIN_WAIT2 at 44.65 and
  45.63 ms with two bytes before the FIN against 4.52 ms for a FIN alone is what one run recorded;
  the kernel timer was not isolated, and every /proc poll is good to about one scan (5.59 ms
  median).
- **The orphan expiry was watched once per row type**, three connections in parallel. The rule
  that a row lives until the last process holding its fd exits (a forked child keeps it open after
  the parent's close()) is a kernel rule, not something this probe measured.
- **A documentation quotation is not a measurement.** Every number comes from the recorded JSON;
  RFC 9293, the Python documentation, tcp(7), the Linux kernel ip-sysctl documentation and six
  CPython 3.12.16 stdlib source lines are quoted to explain them, with sha256 in
  `sources/downloads.json` and `sources/clients/manifest.json`.

Article: <https://techbobby.com/too-many-close-wait-sockets-the-side-that-never-called-close/>
