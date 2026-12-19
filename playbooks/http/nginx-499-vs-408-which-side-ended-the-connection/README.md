# nginx 499 vs 408: which side ended the connection

A reverse proxy in Python that answers the same ending table nginx 1.27.3 uses, the socket scenarios
that stage each row, and 33 tests that hold the table still.

## Short answer

- **`499`** — the request was complete and nginx was working on it when the client left. If nothing of
  the response had been written, the access line holds 499; once a byte had gone out, the line keeps
  the response's own status and only `$body_bytes_sent` stops short, so a 200 with a short body count
  is the same event.
- **`408`** — a timer fired between two reads: `client_header_timeout` before the head (measured
  1,001 ms on a 1.0 s timer, 5/5 runs), `client_body_timeout` before the body, or `send_timeout` while
  the client stopped reading.
- **`400`** — the head or body never finished (`client prematurely closed connection`). There was no
  complete request for nginx to abandon, which is why this is not a 499.
- **`502` / `504`** — the origin, not the client: it dropped the connection while nginx read the
  response header (`502`), or missed `proxy_read_timeout` (`504`).
- **No access line at all** — a connection closed before its first byte, or an idle keepalive
  connection, produces nothing to attribute.

What was measured, and what was not: the rows come from nginx `release-1.27.3` source, and each
staged row runs over a real loopback socket through a Python proxy in `sandbox/closer.py` that applies
nginx's own rule (`ngx_http_terminate_request`, `ngx_http_free_request`). No nginx binary was
installed on the machine that produced these numbers, so no figure here is a measurement of nginx
itself; the tests replay the recorded values instead of starting nginx.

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

The four `error` events, a clean `eof` in `sending to client` and a `reset` in `keepalive` are read
from the source rather than run; `sandbox/closer.py` marks every row the same way the article's table
does. Timings come from loopback on one host: CPython 3.12.16, glibc 2.41, kernel 6.12.118, 4 vCPUs.
The configured timers are the portable part; the milliseconds between a byte and a status belong to
that host's kernel and scheduler.

## Classify your own error

`closer` has no `classify()`: nginx has already written the status, so the module only has to say
which side ended the request and what to change. `parse_access()` reads one line in the format the
page recommends (`$request_time` and `$upstream_response_time` included), and `verdict()` and
`advice()` answer from it.

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import closer
    row = closer.parse_access('10.0.0.7 - - [17/Dec/2026:00:40:02 +0900] \"GET /slow HTTP/1.1\" 499 0 \"-\" \"python-requests/2.34.2\" rt=2.004 urt=1.998')
    print(row)
    print(closer.verdict(row))
    print(closer.advice(row))"

    AccessLine(remote='10.0.0.7', request='GET /slow HTTP/1.1', status=499, bytes_sent=0, request_time=2.004, upstream_time=1.998)
    the client left while nginx was working on a complete request
    shorten the wait before the first byte, or raise the client's timeout

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import closer
    row = closer.parse_access('10.0.0.7 - - [17/Dec/2026:00:40:02 +0900] \"POST /upload HTTP/1.1\" 408 12 \"-\" \"curl/8.5.0\" rt=1.001 urt=-')
    print(row)
    print(closer.verdict(row))
    print(closer.advice(row))"

    AccessLine(remote='10.0.0.7', request='POST /upload HTTP/1.1', status=408, bytes_sent=12, request_time=1.001, upstream_time=None)
    the client did not finish sending, or stopped reading, inside the timeout
    raise client_header_timeout or client_body_timeout for this route

The two fields that separate a useful answer from a guess are `rt` (`$request_time`) and `urt`
(`$upstream_response_time`), the aliases this playbook's `LOG_FORMAT` adds to the access line. An
upstream response time (`urt`, `$upstream_response_time`) of a second or more sends `499` and `408`
down the "the client gave up waiting" branch, and `-` sends them down the "the client stopped sending
or reading" branch. A log without those two fields can tell you the status but not which side of
the wait it came from.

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

Each probe binds loopback ports, writes `results/<name>.json`, and reads nothing else. The tests need
nothing beyond the standard library and `pytest`, and they bind loopback ports, so run them on a
throwaway machine or in a container.

## What it cannot tell you

- The proxy is Python, not nginx. Every row is taken from nginx `release-1.27.3` source and
  documentation, and the reproduction runs the row over a real socket; no claim here is a
  measurement of an nginx binary, because none was installed.
- The milliseconds are loopback on one host. The configured timers are portable; the gap between a
  byte and a status is that host's kernel and scheduler.
- HTTP/1.1 only. The HTTP/2 row (`RST_STREAM` → 499) is read from `ngx_http_v2.c`.
- Six rows loopback cannot stage: the four read `error` events, a clean close mid-response, and a
  reset between two requests.
- `probes/06_literature.py` needs `nginx-src/` and `docs/`; `sources/fetch.sh` fills both from the
  release tag. `sources/quotes.txt` has the quoted lines with file, line and URL.
- It cannot tell you which client gave up. The 499 says the other side closed; the address and the
  `User-Agent` in the same line are the only evidence of who it was.

The JSON every figure in the article was rendered from is in the article's archive:
<https://techbobby.com/wp-content/uploads/2026/12/nginx-499-vs-408-records-2.zip>. It also carries the
probe output files and the same tests.

Article: <https://techbobby.com/nginx-499-vs-408-which-side-ended-the-connection/>
