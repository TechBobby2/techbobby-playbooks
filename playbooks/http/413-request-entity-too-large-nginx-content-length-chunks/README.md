# 413 Request Entity Too Large — nginx checks the header, aiohttp counts

One status code, four places a request body can stop, and a different message at each. This
playbook measures a Python stack end to end: 15 nginx cells across 6 configs, 11 aiohttp
`client_max_size` cells, 10 aiohttp `request.content` streaming cells, 10 aiohttp
`request.post()` / `request.multipart()` cells, 3 `part.read_chunk()` loop cells, 6 FastAPI
`Form()` / `request.form(max_part_size=...)` cells, 15 Gunicorn/Uvicorn/FastAPI cells, 15
Gunicorn worker-class cells (sync, gthread, gevent, tornado, uvicorn), 2 Gunicorn
CONTENT_LENGTH-only cells, 8 client cells, 4 curl `Expect` cells at the 1 MiB boundary, 8
timing cells x 5 sessions x 9 rounds, and the two quick-fix snippet scripts, plus 37
quotations (10 documentation passages and 27 source lines) verified against the saved copies.
All on Linux 6.12.123-guest-1.2 (x86_64) with glibc 2.41 and CPython 3.12.16, every cell
repeated 5 times unless stated. nginx 1.26.3, aiohttp 3.14.5, Starlette 1.10.0, FastAPI
0.162.7, Uvicorn 0.54.0, Gunicorn 27.0.1, python-multipart 0.0.37 and curl 8.14.1.
`sandbox/payloadlimit.py` plans the layer stack, names the first layer a body size meets and
classifies a 413 response or log line. 26 pytest checks hold the records (22 replay, 4 live).

## Short answer

- **nginx answers from the header first.** At the default `client_max_body_size 1m`
  (1,048,576 bytes) the 1,048,576-byte body returned 200 and reached the backend; 1,048,577
  returned 413 with a 183-byte HTML page titled `413 Request Entity Too Large` and no backend
  hit. `2m` accepted 2,097,152 bytes, `0` returned 200 for 4,194,304, and a location-level
  `25m` accepted the 1,048,577-byte body the default refused. `proxy_request_buffering off`
  still returned 413, and an `error_page 413` block swapped the HTML for 51 bytes of JSON
  under the same status.
- **Chunked bodies are counted while they arrive.** A chunked 1,048,576 bytes returned 200;
  1,048,577 got 413 after 1,048,577 bytes were sent, and a 2 MiB chunked body after 1,114,112
  bytes (1,048,576 + 65,536). The error log says `client intended to send too large body:
  1048577 bytes` for a declared length and `client intended to send too large chunked body:
  1048576+65536 bytes` for a chunk. Headers for a 2,097,152-byte upload got 413 at once, with
  no 100 Continue.
- **aiohttp counts in `read()`, `post()` and `multipart()` — and nowhere else.** With the
  default `client_max_size` 1,048,576, a 1,048,577-byte body raised 413 with
  `Maximum request body size 1048576 exceeded.` through `await request.read()`, `await
  request.post()` (urlencoded, multipart text, multipart file) and `request.multipart()`'s
  `part.read()`. A handler that never reads answered 200 to a 2 MiB body;
  `request.content.iter_chunked()`, `readany()`, `content.read()` and a while loop of
  `part.read_chunk(65536)` returned 200 for 1,048,577 and 2,097,152 bytes at the same cap.
  `client_max_size=1024` moved the cut to 1,025 bytes with `... 1024 exceeded.`, and 0
  returned 200 for 4,194,304.
- **Gunicorn and Uvicorn cut nothing by default.** Both read a 5 MiB body and dechunked a
  5 MiB chunked body to 5,242,880 bytes. All five Gunicorn worker classes dechunked it
  through `wsgi.input.read()` to EOF; a WSGI app that reads only `CONTENT_LENGTH` bytes saw
  received 0 for the same chunked body. A headers-only chunked request got no reply within
  2 s from any worker class.
- **FastAPI's limit is a 400 on text form fields and skips files.** A multipart text field of
  1,048,577 bytes returned 400 `Part exceeded maximum size of 1024KB.`; for urlencoded forms
  the field name counts too (value 1,048,572 returned 400 `Field exceeded maximum size of
  1024KB.`). File parts skip `max_part_size` and spool to disk past 1,048,576 bytes (200 for
  1,048,577 and 5,242,880, rolled true). In 0.162.7 a handler that declares `Form()`
  parameters cannot raise the limit: FastAPI calls `await request.form()` with no arguments.
  A handler that takes the Request and calls `await request.form(max_part_size=2,097,152)`
  returned 200 for 1,048,577 and 2,097,152 bytes and 400 `Part exceeded maximum size of
  2048KB.` at 2,097,153. Upstream `fastapi/routing.py` on master and in the 0.165.0 and
  0.168.5 releases adds a per-route `form_limits` option with `max_part_size` (source read,
  not run here).
- **The client decides whether the refusal is seen.** curl 8.14.1 exits 0 on HTTP 413 unless
  `--fail` is passed (then exit 22). It sends `Expect: 100-continue` only when the body is
  larger than 1,048,576 bytes: 0 of 5 runs at 1,048,576, 5 of 5 at 1,048,577. Against nginx
  at 1m the 1,048,577-byte body got 413 with 0 bytes uploaded, while the 1,048,576-byte body
  carried no Expect and went out in full. `http.client` and aiohttp `ClientSession` read the
  413 with a 183-byte body and no exception, even at 16 MiB.

## What it measured

| Layer | Boundary | Measured result |
|---|---|---|
| nginx 1.26.3, default 1m | 1,048,576 / 1,048,577 | 200 (1 backend hit) / 413, 183-byte HTML, 0 hits |
| nginx chunked | 1,048,577; 2 MiB | 413 after 1,048,577; 413 after 1,114,112 bytes sent |
| nginx `2m` / `0` / location `25m` | 2,097,152 / 4,194,304 / 1,048,577 | 200 / 200 / 200 |
| aiohttp `read()`, default | 1,048,576 / 1,048,577 | 200 / 413 `Maximum request body size 1048576 exceeded.` |
| aiohttp `post()` urlencoded, multipart text, file | 1,048,576 / 1,048,577 | 200 / 413 same message |
| aiohttp `multipart()` `part.read()` | 1,048,576 / 1,048,577 | 200 / 413 same message |
| aiohttp `part.read_chunk(65536)` loop | 1,048,576; 1,048,577; 2,097,152 | 200 for all three |
| aiohttp `iter_chunked` / `readany` / `content.read()` | 1,048,577; 2,097,152 | 200, bytes received in full |
| aiohttp `client_max_size=1024` / `0` | 1,025 / 4,194,304 | 413 `... 1024 exceeded.` / 200 |
| Gunicorn 27.0.1, Uvicorn 0.54.0 | 5 MiB, chunked 5 MiB | 200, received 5,242,880; 5 worker classes same |
| Starlette multipart text field | 1,048,576 / 1,048,577 | 200 / 400 `Part exceeded maximum size of 1024KB.` |
| Starlette urlencoded (name `field`) | value 1,048,571 / 1,048,572 | 200 / 400 `Field exceeded maximum size of 1024KB.` |
| Starlette file part | 1,048,576 / 1,048,577 / 5,242,880 | 200, rolled false / true / true |
| FastAPI `Form()` parameter handler | 1,048,577 | 400 `Part exceeded maximum size of 1024KB.` |
| `request.form(max_part_size=2,097,152)` | 1,048,577; 2,097,152; 2,097,153 | 200; 200; 400 `... 2048KB.` |
| curl 8.14.1, Expect threshold | 1,048,576 / 1,048,577 | Expect 0/5 / 5/5; nginx: 200 uploaded in full / 413, 0 bytes |

Timing per call (median, 5 sessions x 9 rounds): nginx 413 from headers 80.260 µs, nginx
1 MiB round trip 2,568.182 µs, aiohttp 413 (1,025 bytes) 310.330 µs,
`payloadlimit.classify()` 0.560 µs, `explain()` 1.510 µs, `layer_plan()` 2.200 µs.

## Run it

    python3 -m pytest tests -q      # 26 checks: the module, every recorded cell, the
                                    # quotations, a live re-run of the two boundaries
    python3 probes/00_download_sources.py  # fetch docs and copy library sources
    python3 probes/01_host.py       # interpreter, server versions, defaults
    python3 probes/02_nginx.py      # 15 nginx cells (Content-Length, chunked, Expect)
    python3 probes/03_aiohttp.py    # 11 aiohttp client_max_size cells
    python3 probes/04_backends.py   # 15 Gunicorn/Uvicorn/FastAPI cells
    python3 probes/05_clients.py    # 8 curl/http.client/aiohttp client cells
    python3 probes/06_sources.py    # verify 37 quotations (10 docs + 27 source)
    python3 probes/07_module.py     # payloadlimit.py CLI and measured classifications
    python3 probes/08_quickfix.py   # the five shell checks, replayed 5 times each
    python3 probes/10_snippets.py   # the two quick-fix snippets, 5 runs each
    python3 probes/12_timing.py     # 8 timing cells x 5 sessions x 9 rounds
    python3 probes/14_workers.py    # 15 Gunicorn worker-class cells (needs gevent, tornado)
    python3 probes/15_stream.py     # 10 aiohttp request.content streaming cells
    python3 probes/16_post.py       # 10 aiohttp request.post() / request.multipart() cells
    python3 probes/17_multipart_chunk.py  # 3 request.multipart() part.read_chunk() cells
    python3 probes/18_curl_expect.py      # 4 curl Expect cells at the 1 MiB boundary
    python3 probes/19_gunicorn_cl_only.py # 2 Gunicorn CONTENT_LENGTH-only cells
    python3 probes/20_fastapi_form.py     # 6 FastAPI Form() / request.form() cells

Requirements: Linux x86-64, CPython 3.12, pytest and aiohttp (the snippet scripts and one
live cell start an aiohttp server). One live cell starts nginx 1.26.3 from the path in
`probes/common.py`; without that binary it is skipped and the other 25 checks run. Nothing
needs root or a network. `results/13_preexisting.json` is the overlap check against the
published posts; its probe is not part of this folder because it reads the site's WordPress
credential from the environment.

## Diagnose it

`sandbox/payloadlimit.py` is standard library only:

    import payloadlimit as pl
    plan = pl.layer_plan("25m", 1048576, "free")   # layers in request order + lowest_limit
    pl.first_to_reject(plan, 30 * 1024 * 1024)     # the layer a 30 MiB body meets first
    pl.classify(413, "Maximum request body size 1048576 exceeded.")   # aiohttp-body
    pl.explain(413, body, server)                  # dict: kind, limit_bytes, next step
    pl.nginx_limit(config)                         # last client_max_body_size, or 1 MiB
    pl.parse_size("25m")                           # 26214400

    $ python3 sandbox/payloadlimit.py
    layers: nginx=1 MiB, aiohttp=1 MiB -> lowest limit: nginx at 1 MiB (header-time for Content-Length; chunk-time for chunked)
    413 nginx-413: limit unknown; raise client_max_body_size in the server or location block, or send smaller parts
    413 aiohttp-body: limit 1 MiB; raise client_max_size on the Application or send smaller parts
    400 starlette-part: limit 1 MiB; raise max_part_size in request.form(max_part_size=...) or send a file part

`layer_plan()` keeps every layer with a non-zero limit in request order (Cloudflare edge,
nginx, aiohttp) and names the smallest as `lowest_limit`, which is not always the layer that
answers first: with nginx 25m, aiohttp 1 MiB and Cloudflare Free, `first_to_reject()` gives
nginx for 30 MiB, aiohttp for 2 MiB and Cloudflare for 150 MiB. `classify()` checks the
measured message patterns before the Server header and status, so a custom error page falls
back to `nginx-413` when the header says nginx and to `generic-413` otherwise; add a
(kind, regex) pair to `PATTERNS` to name one. `nginx_limit()` is a text scan, not a parser:
the last match wins wherever it sits, and a commented line is read too. The CLI prints the
default stack and three sample classifications, or takes `--nginx`, `--aiohttp`,
`--cloudflare`, `--size`, `--status`, `--body`, `--server` and `--json`; `--json` adds the
layer a body meets first (`first_for_size`) only when `--size` is given.
`sandbox/snippet_before.py` and `sandbox/snippet_after.py` are the same 20-line aiohttp app
with `client_max_size=1024` and `=2048`, the single line that differs.

## What it cannot tell you

- **One host, one release per server, loopback only.** No TLS, HTTP/2 or HTTP/3, Windows or
  macOS, other nginx or Gunicorn releases, the eventlet worker, uvloop versus asyncio, the
  live Cloudflare edge, a Kubernetes ingress-nginx controller, reverse proxies other than
  nginx, or production load.
- **Cloudflare's 100 MB / 200 MB / 5 GB ceilings and Kubernetes `proxy-body-size` are
  documentation, not measurements.** No request reached a Cloudflare edge or a cluster here.
- **curl cells without Expect report a range.** The uploaded-byte count before the 413
  depends on socket buffering (65,376 to 261,984 for 2 MiB; up to 327,520 with `--fail`).
- **A documentation or source quotation is not a measurement.** Every number comes from the
  recorded JSON under `results/`; `sources/` holds the saved pages and source lines with
  sha256 in `sources/downloads.json`.

Article: <https://techbobby.com/413-request-entity-too-large-nginx-content-length-chunks/>
