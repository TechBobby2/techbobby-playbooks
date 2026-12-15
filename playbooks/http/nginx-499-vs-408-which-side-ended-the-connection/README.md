# nginx 499 vs 408: which side ended the connection

A reverse proxy in Python that answers the same ending table nginx 1.27.3 uses, the 17 socket
scenarios that produce each ending, and 33 tests that hold the table still.

Article: <https://techbobby.com/nginx-499-vs-408-which-side-ended-the-connection/>

## Run it

    python3 -m pytest tests -q

    33 passed in 2.91s

The table itself, from `sandbox/closer.py`:

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox')
    from closer import ENDINGS, logged, ending
    row = ending('sending to client', 'reset')
    print(row.status, row.keeps)
    print(logged(row, sent=131072, status=200))
    print(len(ENDINGS))"
    499 True
    200
    22

The request was finalised as a 499, and the access line still holds the 200 the response already
had, because a byte of it had gone out. `logged()` is that rule
(`ngx_http_terminate_request`).

One probe, to reproduce a section of the article:

    python3 probes/02_endings.py

Each probe binds loopback ports, writes `results/<name>.json`, and reads nothing else.

## What it measured

| Ending | Access log | Recorded here |
|---|---|---|
| `timeout` in `waiting for request` | no line | header timer reached, connection closed |
| `timeout` in `reading request line and headers` | 408 | 1,001 ms after the client's last byte, timer 1.0 s, 5/5 runs |
| `eof` in `reading request line and headers` | 400 | 50 ms after the last byte, with `client prematurely closed connection` |
| `eof` in `processing request` | 499 | written 0.1 ms after the close (0.2 ms at worst), origin delay 2.0 s |
| `reset` in `processing request` | 499 | written 0.2 ms after the reset |
| `reset` in `sending to client` | 200, 131,072 bytes sent | 4,000,000-byte body cut mid-write, 5/5 runs |
| `timeout` in `sending to client` | 200, 163,840 bytes sent | `send_timeout` fired 1,303 ms in |
| `timeout` in `keepalive` | no line | server closed 1,502 ms after the response, 1.5 s timer |

The four `error` events, a clean `eof` in `sending to client` and a `reset` in `keepalive` are
read from the source rather than run; `sandbox/closer.py` marks every row the same way the
article's table does.

## Limits

- The proxy is Python, not nginx. Every row is taken from nginx `release-1.27.3` source and
  documentation, and the reproduction runs the row over a real socket; no claim here is a
  measurement of an nginx binary, because none was installed.
- Timings come from loopback on one host (CPython 3.12.16, glibc 2.41, kernel 6.12.118, 4 vCPUs).
  The configured timers are portable; the milliseconds between a byte and a status are that
  host's kernel and scheduler.
- HTTP/1.1 only. The HTTP/2 row (`RST_STREAM` → 499) is read from `ngx_http_v2.c`.
- Six rows loopback cannot stage: the four read `error` events, a clean close mid-response, and a
  reset between two requests.
- `probes/06_literature.py` needs `nginx-src/` and `docs/`; `sources/fetch.sh` fills both from
  the release tag. `sources/quotes.txt` has the quoted lines with file, line and URL.

## Records

The JSON every figure in the article was rendered from is in the article's archive:
<https://techbobby.com/wp-content/uploads/2026/12/nginx-499-vs-408-records-2.zip>. It also
carries the probe output files and the same tests.
