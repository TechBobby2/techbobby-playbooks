# 431 Request Header Fields Too Large: five servers, five cut points

A request line, one header field line, the field count and the whole header block meet a
different limit on each Python HTTP server, and past the limit each sends a different answer.
This playbook measures those limits on loopback: 20 boundary cells x 7 runs (140 runs) on Linux
6.12.123-guest-1.2 (x86_64) with glibc 2.41 and CPython 3.12.16 — gunicorn 27.0.1 (sync worker),
aiohttp 3.14.5, http.server (ThreadingHTTPServer), uvicorn 0.54.0 under `--http httptools` and
`--http h11`, and gunicorn `-k uvicorn.workers.UvicornWorker` over Starlette 1.10.0. Beside the
matrix sit 13 uvicorn-h11 cells, 12 tuning cells, 14 refusal cells, 6 cut-point cells with a
chunk-size control, 4 boundary cells, 7 flag cells and 3 refusal cells for gunicorn's own ASGI
worker (`-k asgi`), and a stderr check for the UvicornWorker deprecation warning.
`sandbox/headroom.py` turns a request into a verdict per profile. 39 pytest checks hold the
records.

## Short answer

- **gunicorn (sync and `-k asgi`) stops a request line at 4,094 bytes, a field line at 8,188 and
  the count at 100 fields.** The line gets `414 URI Too Long`, the field or the count gets
  `431 Request Header Fields Too Large`, and every refusal carries `Connection: close`. The
  field limit counts the CRLF, so the 8,190-byte setting accepts 8,188 bytes of line.
- **gunicorn's flags: `--limit-request-line` is clamped at 8,190; `0` does lift it; a field-size
  of `0` does nothing.** `--limit-request-line 9000` gave the same 8,190 boundary; `0` was not
  rejected up to the 2,000,000-byte probe cap. `--limit-request-field_size 0` stayed at 8,188
  (the value is replaced by 8,190 before parsing); `16384` gave 16,382. `--limit-request-fields
  200` and `300` gave 200 and 300 fields, Host included.
- **aiohttp answers `HTTP/1.0 400 Bad Request` for all three and never sends 431.** It cuts at
  8,203 request-line bytes (8,190 of target), 8,198 field-line bytes (8,190 of value plus
  `X-Test: `) and 128 headers. Its handler measures the target only and the value only: a POST
  adds one byte to the line, and a longer header name moves the line boundary while the value
  boundary stays. `AppRunner` keyword arguments move them (`max_line_size=16384` gave 16,397,
  `max_field_size=16384` gave 16,392, `max_headers=256` gave 256); `web.run_app` forwards none.
- **http.server allows a 65,534-byte line and field and 99 fields.** It answers `414
  Request-URI Too Long` for the line and `431 Line too long` / `431 Too many headers` for the
  other two. The count includes the blank line that ends the headers.
- **uvicorn `--http httptools` has no field, count or block limit up to the probe caps** (a
  1,000,000-byte field, 20,000 headers, a 2,000,000-byte block) and stops the request line at
  65,548 bytes with `400 Bad Request`. `--http auto` uses httptools only when
  `uvicorn[standard]` is installed; a plain `pip install uvicorn` falls back to h11.
- **uvicorn `--http h11` rejects `400` when the buffer of an incomplete event passes 16,384
  bytes, not when a header crosses a fixed size.** In 4,096-byte pieces the request line and one
  field line reached 20,480 bytes and a many-header block 19,997; in 8,192-byte pieces 23,993;
  in 16,384-byte pieces 31,985. Raised to 65,536 with `--h11-max-incomplete-event-size`, the
  boundary moved to 68,948 and 72,944. In one write, 65,951 bytes passed 7/7 runs, 98,918 passed
  4/7 (33/40 in a follow-up), and 131,917 and above were refused 7/7 (0/20); a two-write
  control with a 5 ms pause accepted 16,384 in 7/7 and refused 16,385 in 7/7.
- **gunicorn `-k uvicorn.workers.UvicornWorker` ignores the gunicorn limits.** With
  `--limit-request-line 100` the boundary stayed 65,548; `--limit-request-field_size 100` let a
  300,000-byte field through to the probe cap. The module is deprecated: the
  `DeprecationWarning` appeared with `PYTHONWARNINGS=default` and not at `--log-level error` or
  `info`.
- **gunicorn `-k asgi` uses gunicorn's own parser for an ASGI app.** Its defaults and answers
  match the sync worker row for row, and the three flags apply. Only the `0` results differ:
  `--limit-request-field_size 0` let a 100,000-byte field through, `--limit-request-fields 0`
  let 40,000 headers through, and `--limit-request-line 0` reached 1,200,014 in 6 of 7 runs
  (one run 1,120,323).
- **Cut points with a 200,000-byte field in 1,024-byte pieces:** aiohttp answered after 9,216
  bytes (range 9,216 to 10,240), http.server after 66,560 and uvicorn h11 after 17,408.
  gunicorn, uvicorn httptools and the UvicornWorker read all 200,036 bytes first; gunicorn then
  answered 431, the other two 200.
- **Every refusal closes the socket.** 11 of the 14 refusal cells carried `Connection: close`
  (gunicorn, uvicorn, http.server); the 3 aiohttp cells answered HTTP/1.0 without it and closed
  too. curl returned exit code 0 with HTTP 431; httpx returned 431 without raising.

## What it measured

The default matrix, largest accepted value per dimension (7 runs each; all 20 cells agreed in
7/7 runs). "Not rejected to" is the probe cap, not a proof of no limit.

| Server | Request line | One field line | Fields | Header block | Answer |
|---|---:|---:|---:|---:|---|
| gunicorn 27.0.1 sync, WSGI | 4,094 | 8,188 | 100 | 98,918 | 414 / 431 |
| gunicorn 27.0.1 `-k asgi`, Starlette | 4,094 | 8,188 | 100 | 98,918 | 414 / 431 |
| aiohttp 3.14.5 `web.run_app` | 8,203 | 8,198 | 128 | 126,917 | 400 |
| http.server ThreadingHTTPServer | 65,534 | 65,534 | 99 | 97,919 | 414 / 431 |
| uvicorn 0.54.0 `--http httptools` | 65,548 | not rejected to 1,000,000 | not rejected to 20,000 | not rejected to 2,000,000 | 400 (line) |
| gunicorn `-k uvicorn.workers.UvicornWorker` | 65,548 | not rejected to 1,000,000 | not rejected to 20,000 | not rejected to 2,000,000 | 400 (line) |

One setting per cell (default boundary -> boundary after):

| Setting | Before | After |
|---|---:|---:|
| gunicorn `--limit-request-line 8190` | 4,094 | 8,190 |
| gunicorn `--limit-request-line 0` | 4,094 | not rejected to 2,000,000 |
| gunicorn `--limit-request-line 9000` | 4,094 | 8,190 (clamped) |
| gunicorn `--limit-request-field_size 16384` | 8,188 | 16,382 |
| gunicorn `--limit-request-field_size 0` | 8,188 | 8,188 |
| gunicorn `--limit-request-fields 200` | 100 | 200 |
| gunicorn `--limit-request-fields 300` | 100 | 300 |
| UvicornWorker `--limit-request-line 100` | 65,548 | 65,548 (ignored) |
| UvicornWorker `--limit-request-field_size 100` | 1,000,000 | not rejected to 300,000 |
| `AppRunner` `max_line_size=16384` | 8,203 | 16,397 |
| `AppRunner` `max_field_size=16384` | 8,198 | 16,392 |
| `AppRunner` `max_headers=256` | 128 | 256 |
| `-k asgi --limit-request-line 100` | 4,094 | 100 (7/7 runs) |
| `-k asgi --limit-request-line 8190` | 4,094 | 8,190 (7/7) |
| `-k asgi --limit-request-line 0` | 4,094 | 1,200,014 (6/7; one run 1,120,323) |
| `-k asgi --limit-request-field_size 16384` | 8,188 | 16,382 (7/7) |
| `-k asgi --limit-request-field_size 0` | 8,188 | not rejected to 100,000 (7/7) |
| `-k asgi --limit-request-fields 200` | 100 | 200 (7/7) |
| `-k asgi --limit-request-fields 0` | 100 | not rejected to 40,000 (7/7) |

uvicorn `--http h11` in fixed-size pieces (each piece a separate read, 4 ms pause):

| Chunk | Dimension | Largest accepted | Read boundary |
|---:|---|---:|---:|
| 4,096 | request line | 20,480 | 20,480 |
| 4,096 | one field line | 20,480 | 20,480 |
| 4,096 | header block | 19,997 | 20,480 |
| 8,192 | header block | 23,993 | 24,576 |
| 16,384 | header block | 31,985 | 32,768 |

uvicorn `--http h11`, whole request sent in one write (7 runs per size):

| Request bytes | Accepted / runs | Statuses in order |
|---:|---:|---|
| 32,984 | 7 / 7 | 200, 200, 200, 200, 200, 200, 200 |
| 49,967 | 7 / 7 | 200, 200, 200, 200, 200, 200, 200 |
| 65,951 | 7 / 7 | 200, 200, 200, 200, 200, 200, 200 |
| 98,918 | 4 / 7 | 400, 200, 400, 400, 200, 200, 200 |
| 131,917 | 0 / 7 | 400, 400, 400, 400, 400, 400, 400 |
| 163,917 | 0 / 7 | 400, 400, 400, 400, 400, 400, 400 |

A follow-up sent 40 single writes of 98,918 bytes (33 accepted, 82.5%), 20 at 65,951 (18
accepted, 2 refused) and 20 at 131,917 (0 accepted). A split control with a 5 ms pause after
the first write: 8,192 bytes accepted 2/7, 16,384 accepted 7/7, 16,385 refused 7/7, 20,480
refused 7/7.

The 14 refusal cells (7 runs each):

| Server | Limit crossed | Status | Reason phrase | Refusal body |
|---|---|---:|---|---|
| gunicorn | request line | 414 | `URI Too Long` | HTML page, `Request Line is too large (4104 > 4094)` |
| gunicorn | one field line | 431 | `Request Header Fields Too Large` | HTML page naming the field limit |
| gunicorn | header count | 431 | `Request Header Fields Too Large` | HTML page naming the count limit |
| aiohttp | request line | 400 | `Bad Request` | `Got more than 8190 bytes when reading: ...` |
| aiohttp | one field line | 400 | `Bad Request` | `Got more than 8190 bytes when reading: ...` |
| aiohttp | header count | 400 | `Bad Request` | `Too many headers received` |
| http.server | request line | 414 | `Request-URI Too Long` | HTML error page |
| http.server | one field line | 431 | `Line too long` | HTML error page |
| http.server | header count | 431 | `Too many headers` | HTML error page |
| uvicorn h11 | request line | 400 | `Bad Request` | `Invalid HTTP request received.` |
| uvicorn h11 | one field line | 400 | `Bad Request` | `Invalid HTTP request received.` |
| uvicorn h11 | header count | 400 | `Bad Request` | `Invalid HTTP request received.` |
| uvicorn httptools | request line | 400 | `Bad Request` | `Invalid HTTP request received.` |
| UvicornWorker | request line | 400 | `Bad Request` | `Invalid HTTP request received.` |

gunicorn `-k asgi` refusals: 414 `Request line is too large`, 431 `Request header field is too
large`, 431 `Too many headers`, all with `Connection: close` (7/7 runs each).

Cut points: a 200,000-byte `X-Big` field in 1,024-byte pieces with a 1 ms check (7 runs each):

| Server | Answered at | Range | Status | Early |
|---|---:|---|---:|---|
| gunicorn | 200,036 | 200,036 | 431 | no |
| aiohttp | 9,216 | 9,216 to 10,240 | 400 | yes |
| http.server | 66,560 | 66,560 | 431 | yes |
| uvicorn h11 | 17,408 | 17,408 | 400 | yes |
| uvicorn httptools | 200,036 | 200,036 | 200 | no |
| gunicorn UvicornWorker | 200,036 | 200,036 | 200 | no |

The chunk-size control repeated the field in 4,096-byte pieces with the 1 ms check and in 1,024
bytes with no pause. With 4,096-byte pieces the early answers moved to aiohttp 12,288 (one run
16,384), http.server 69,632 and uvicorn h11 20,480, and the three full-read servers stayed at
200,036. With no pause the first observable answer moved later and varied: uvicorn h11 median
40,960 (range 33,792 to 132,096).

## Run it

    python3 -m pytest tests -q

    39 passed in 1.03s

The 39 checks are 36 replay tests (the headroom module against every recorded boundary, the
records, the 29 quotations, the quick-fix snippet) and 3 live cells that start gunicorn,
aiohttp and http.server on loopback. `requirements.txt` pins pytest 8.3.4, gunicorn 27.0.1,
uvicorn 0.54.0, aiohttp 3.14.5, h11 0.16.0, httptools 0.9.0, starlette 1.10.0 and httpx 0.28.1.
probes/05_status.py also calls the installed `curl`.

    python3 probes/01_host.py          # interpreter, library versions, socket defaults
    python3 probes/02_defaults.py      # 20 boundary cells x 7 runs
    python3 probes/03_h11.py           # 13 uvicorn h11 cells x 7 runs
    python3 probes/03b_h11_race.py     # 40 single writes, 20-run endpoints, split control
    python3 probes/04_tuning.py        # 12 tuning cells x 7 runs
    python3 probes/05_status.py        # 14 refusal cells x 7 runs + curl and httpx
    python3 probes/06_cut.py           # 6 cut-point cells x 7 runs
    python3 probes/06_cut_control.py   # 4 KiB and no-pause chunk-size control
    python3 probes/07_sources.py       # verify the 29 quotations (10 docs + 19 source lines)
    python3 probes/09_example.py       # record headroom.py output for an 8,200-byte header
    python3 probes/10_worker_warning.py # stderr of gunicorn -k UvicornWorker starts
    python3 probes/12_gasgi.py         # gunicorn -k asgi: boundaries, flags, refusals
    python3 probes/00_download_sources.py # re-fetch the docs and copy installed sources (network)

## Diagnose it

`sandbox/headroom.py` is standard library only. `LIMITS` holds seven profiles (gunicorn,
gunicorn_asgi, gunicorn_uvicorn_worker, uvicorn_httptools, uvicorn_h11, aiohttp, http_server),
each with the largest accepted value per dimension and the status a larger value gets.
`wire_sizes(method, target, headers)` returns the line, target, largest field line, largest
field value, count and total. `evaluate(profile, sizes)` returns ok, a refusal with its code,
or None for the h11 buffer; `evaluate_all(sizes)` runs all seven profiles.

    $ python3 sandbox/headroom.py --line 42 --field 8200 --count 30 --total 8400
    gunicorn                 431  field 8200 > 8188
    gunicorn_asgi            431  field 8200 > 8188
    gunicorn_uvicorn_worker  ok   (fits every limit)
    uvicorn_httptools        ok   (fits every limit)
    uvicorn_h11              ok   (fits the buffer)
    aiohttp                  400  field_value 8192 > 8190
    http_server              ok   (fits every limit)

The exit code is 1 when any profile refuses. Above the 16,384-byte h11 buffer the h11 line
reads `maybe 400`, because that refusal depends on how the bytes arrive.
`sandbox/quickfix.py` is the seven-line wrapper around `wire_sizes` and `evaluate_all`; run it
from this directory (`python3 sandbox/quickfix.py`) after keeping `headroom.py` beside it.

## What it cannot tell you

- **One host, one kernel, one CPython.** Linux 6.12.123-guest-1.2 (x86_64), glibc 2.41, CPython
  3.12.16, 4 vCPUs. No proxy, CDN or load-balancer limit (nginx's
  `large_client_header_buffers`, HAProxy, AWS ALB), no HTTP/2 header list size
  (`SETTINGS_MAX_HEADER_LIST_SIZE`), no TLS, no Windows or macOS, no gthread or gevent worker,
  no uvicorn `--http zttp` (the package is not installed).
- **The h11 single-write sizes are a race between the socket and the event loop.** They are
  reported as accepted counts out of the runs sent, and the count moved between samples (4/7 in
  the first sample, 33/40 in the follow-up at 98,918 bytes).
- **The `-k asgi` line with `--limit-request-line 0` did not settle.** 6 of 7 runs reached
  1,200,014; one stopped at 1,120,323. Every other `-k asgi` flag cell agreed in 7/7 runs.
- **Clients were probed with curl and httpx only.** Timing or client behaviour other than
  those two was not measured; the cut-point byte belongs to the 1 KiB, 1 ms client as much as
  to the server.
- **A documentation quotation is not a measurement.** Every number comes from the recorded
  JSON; the saved documentation pages and installed source lines are quoted to explain them,
  with sha256 in `sources/downloads.json` and `sources/clients/manifest.json`.

Article: <https://techbobby.com/431-request-header-fields-too-large-gunicorn-uvicorn-aiohttp/>
