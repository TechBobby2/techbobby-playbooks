# ContentDecodingError: when the gzip header and the body disagree

A raw socket server that sends 36 recorded response cells to six HTTP clients, seven runs each
(1,512 runs) on Linux 6.12.123-guest-1.2 with glibc 2.41 and CPython 3.12.16: requests 2.34.2,
urllib3 2.8.0, httpx 0.28.1, aiohttp 3.14.5, urllib.request and curl 8.14.1. A br/zstd probe adds
252 runs with brotli 1.2.1, zstandard 0.26.0 and backports.zstd 1.9.0 on PYTHONPATH, and an nginx
1.26.3 probe adds 210 runs. `sandbox/contentcodec.py` is the strict decoder and verdict module,
`sandbox/quickfix.py` is a nine-line `decode_strict()` to copy, and 47 pytest checks hold the
recorded results still.

## Short answer

- **One wrong body draws six answers.** A 200 response with `Content-Encoding: gzip` over a plain
  JSON body made requests raise `requests.exceptions.ContentDecodingError`, urllib3
  `urllib3.exceptions.DecodeError`, httpx `httpx.DecodingError`, aiohttp `aiohttp.ClientPayloadError`
  and curl exit 61 (`Error while processing content unencoding: incorrect header check`), while
  `urllib.request` returned the 145 plain bytes untouched. The five failures are one zlib error
  (`incorrect header check`) after the headers were accepted: the client was decoding the body.
- **A cut gzip stream is not an error in any of the five decoding clients.** A stream cut at half
  its length (71 bytes on the wire) came back as a 40-byte prefix with no error in requests,
  urllib3, httpx, aiohttp and curl; cut after the 10-byte header it came back as 0 bytes; cut inside
  the trailer it came back as the full 145 bytes of payload with no checksum error. A flipped CRC
  byte with the trailer present is the only corrupted gzip body they catch (`incorrect data check`).
- **Double gzip is the quiet failure.** `Content-Encoding: gzip` over a body gzipped twice decoded
  one layer and returned 142 bytes of gzip still inside in every decoding client, with no error.
  `Content-Encoding: gzip, gzip` decoded twice in requests, urllib3, httpx and curl, while aiohttp
  never decoded it (165 raw bytes) because it compares the header with four exact names.
- **Encoding names split the clients.** `x-gzip` was decoded by requests, urllib3 and curl (145
  bytes) and passed through raw (142 bytes) by httpx and aiohttp. `gzip, identity` raised in requests
  and urllib3, decoded in httpx and curl, and stayed raw in aiohttp. `GZIP` in capitals decoded in
  all five.
- **A client without a br or zstd decoder hands the bytes back untouched.** With no brotli or
  zstandard package, plain br and zstd bodies left requests, urllib3, httpx and urllib.request
  returning the 145 bytes unchanged at status 200; aiohttp raised `ClientResponseError` naming the
  package to install, and curl exited 61. With the packages on PYTHONPATH, all five decoding clients
  decoded valid br and zstd streams (102 and 135 bytes) and took the same five failures on a plain
  body under either header.
- **Framing and status do not change the decoder answer.** Chunked, close-delimited and keep-alive
  cells gave the same outcomes as Content-Length; HEAD and 304 cells with a gzip header raised
  nothing in five clients because there is no body to decode; urllib.request raised `HTTPError` for
  the 404 and the two 304 cells before any decoding question.
- **deflate truncation is the one cut cell where the clients disagree.** A zlib stream cut at half
  its length returned a 43-byte prefix with no error from requests, urllib3, httpx and curl, while
  aiohttp raised `ClientResponseError` (`400, message='deflate'`) because it checks `eof` for
  deflate only.

## What it measured

One payload (145 bytes, sha256 `6ce3a536f1eb0936…`) encoded per cell; every body is derived from
it, so lengths compare across cells. 36 cells in seven groups: 7 control, 5 declared-not-applied,
5 truncated, 4 chain, 6 encoding-name, 5 framing and 4 status. All 216 client-cells gave the same
outcome in all seven runs.

| Cell | Wire B | requests | urllib3 | httpx | aiohttp | curl | urllib.request |
|---|---:|---|---|---|---|---|---|
| `gzip_ok` | 142 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 142 raw |
| `gzip_plain` | 145 | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 145 unchanged |
| `gzip_crc` | 142 | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 142 raw |
| `gzip_trunc_half` | 71 | 40 partial | 40 partial | 40 partial | 40 partial | 40 partial | 71 raw |
| `gzip_trunc_header` | 10 | 0 empty | 0 empty | 0 empty | 0 empty | 0 empty | 10 raw |
| `gzip_trunc_trailer` | 138 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 138 raw |
| `deflate_zlib_ok` | 130 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 130 raw |
| `deflate_raw_ok` | 124 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 124 raw |
| `deflate_plain` | 145 | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 145 unchanged |
| `deflate_trunc_half` | 65 | 43 partial | 43 partial | 43 partial | ClientResponseError | 43 partial | 65 raw |
| `gzip_double_once` | 165 | 142 still gzip | 142 still gzip | 142 still gzip | 142 still gzip | 142 still gzip | 165 raw |
| `gzip_double_list` | 165 | 145 decoded | 145 decoded | 145 decoded | 165 raw | 145 decoded | 165 raw |
| `gzip_multi_member` | 170 | 145 decoded | 145 decoded | 20 partial | 145 decoded | exit 23 | 170 raw |
| `gzip_trailing` | 150 | 145 decoded | 145 decoded | 145 decoded | ClientPayloadError | exit 23 | 150 raw |
| `xgzip` | 142 | 145 decoded | 145 decoded | 142 raw | 142 raw | 145 decoded | 142 raw |
| `gzip_upper` | 142 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 142 raw |
| `gzip_identity_list` | 142 | ContentDecodingError | DecodeError | 145 decoded | 142 raw | 145 decoded | 142 raw |
| `br_plain` | 145 | 145 unchanged | 145 unchanged | 145 unchanged | ClientResponseError | exit 61 | 145 unchanged |
| `zstd_plain` | 145 | 145 unchanged | 145 unchanged | 145 unchanged | ClientResponseError | exit 61 | 145 unchanged |
| `unknown_encoding` | 145 | 145 unchanged | 145 unchanged | 145 unchanged | 145 unchanged | exit 61 | 145 unchanged |
| `chunked_gzip_trunc_half` | 71 | 40 partial | 40 partial | 40 partial | 40 partial | 40 partial | 71 raw |
| `gzip_close_delimited` | 142 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 142 raw |
| `keepalive_gzip_trunc_half` | 71 | 40 partial | 40 partial | 40 partial | 40 partial | 40 partial | 71 raw |
| `head_gzip_ok` | 142 | 0 empty | 0 empty | 0 empty | 0 empty | 0 empty | 0 empty |
| `not_modified_gzip` | 0 | 0 empty | 0 empty | 0 empty | 0 empty | 0 empty | HTTPError |

The status code is not part of the decision: a 404 HTML page under a gzip header raised the same
five failures (`gzip_404_plain`). Streaming with `stream=True` / `iter_bytes` changes when the
error appears: on `gzip_crc` requests yielded 9 chunks (144 bytes) before raising
`ContentDecodingError`, while httpx raised `DecodingError` with 0 chunks delivered; on
`gzip_trunc_half` both yielded 3 chunks (40 bytes) and reported a completed read.

br and zstd with the decoder packages installed (`results/07_codecs.json`, 6 cells x 6 clients x 7
runs, 36 client-cells identical in all runs):

| Codec cell | Wire B | requests | urllib3 | httpx | aiohttp | curl | urllib.request |
|---|---:|---|---|---|---|---|---|
| `br_ok` | 102 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 102 raw |
| `br_half` | 51 | 18 partial | 18 partial | 18 partial | 18 partial | 18 partial | 51 raw |
| `br_plain` | 145 | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 145 unchanged |
| `zstd_ok` | 135 | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 135 raw |
| `zstd_half` | 67 | 0 empty | DecodeError | DecodingError | 0 empty | 0 empty | 67 raw |
| `zstd_plain` | 145 | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 145 unchanged |

nginx 1.26.3 in front of the wire server (gzip on, `gzip_proxied any`, `gzip_min_length 1`; 5
upstream cells x 6 clients x 7 runs, 210 runs, 30 client-cells identical):

| Upstream cell | requests | urllib3 | httpx | aiohttp | curl | urllib.request |
|---|---|---|---|---|---|---|
| `plain_identity` | 145 decoded | 145 unchanged | 145 decoded | 145 decoded | 145 decoded | 145 unchanged |
| `gzip_valid` | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 145 decoded | 142 raw |
| `gzip_plain` | ContentDecodingError | DecodeError | DecodingError | ClientPayloadError | exit 61 | 145 unchanged |
| `gzip_no_ce` | 142 still gzip | 142 raw | 142 still gzip | 142 still gzip | 142 still gzip | 142 raw |
| `gzip_trunc_half` | 40 partial | 40 partial | 40 partial | 40 partial | 40 partial | 71 raw |

On `gzip_no_ce` the upstream sent a 142-byte gzip stream with no `Content-Encoding` header; nginx
took it for uncompressed JSON and compressed it again, so the four gzip clients decoded one layer
and returned 142 bytes of gzip still inside with no error.

`results/05_diagnose.json` is `contentcodec.diagnose()` on the 36 wire bodies: 3 no_encoding, 10
ok, 5 empty_with_encoding, 4 not_compressed, 1 bad_stream, 1 checksum_mismatch, 7 truncated, 1
double_encoded, 1 trailing_data, 2 missing_decoder, 1 unknown_coding.

## Run it

    python3 -m pytest tests -q

    47 passed in 2.94s

The 47 checks are 38 replay tests (the module, every recorded cell, the streaming, diagnose, codec
and nginx records, the 29 quotations and the quick-fix module) and 9 live cells. The live cells
start the loopback wire server and call requests, urllib3, httpx, aiohttp, urllib.request and the
installed curl against nine cells. The pins are in `requirements.txt`: requests 2.34.2, urllib3
2.8.0, httpx 0.28.1, h11 0.16.0, aiohttp 3.14.5 and pytest 8.3.4. The live curl checks only assert
exit codes and one message substring; the recorded host ran curl 8.14.1 built with brotli and zstd.

One probe, to reproduce one part of the record:

    python3 probes/01_host.py         # kernel, Python, client versions and features
    python3 probes/02_cells.py        # all 36 cells x 6 clients x 7 runs
    python3 probes/02_cells.py xgzip  # only the named cells, merged into the record
    python3 probes/03_sources.py      # verify the 29 quotations (19 docs + 10 client source lines)
    python3 probes/04_stream.py       # five cells streamed 16 bytes at a time
    python3 probes/05_diagnose.py     # contentcodec.diagnose on the 36 recorded bodies
    python3 probes/06_example.py      # record probes/example_decode.py output
    python3 probes/07_codecs.py       # needs brotli, zstandard, backports.zstd on PYTHONPATH
    python3 probes/08_nginx.py        # needs an nginx binary at .nginx/bin/nginx

The codec probe ran with brotli 1.2.1, zstandard 0.26.0 and backports.zstd 1.9.0 in an isolated
directory on PYTHONPATH; the nginx probe with the Debian nginx 1.26.3 binary. Both are optional:
the matrix and every test run without them.

## Decode strictly, then diagnose

`sandbox/contentcodec.py` is standard-library only. `parse_encoding(header)` returns the codings
lowercased in header order. `decode_body(raw, header)` decodes them last-first: gzip and x-gzip
require the magic bytes, accept several members, refuse trailing bytes, and require the
decompression object's `eof` flag (so a stream cut anywhere, including inside the trailer, raises
`truncated`); deflate tries RFC 1950 zlib then raw RFC 1951; identity is skipped; br and zstd raise
`missing_decoder`; other names raise `unknown_coding`; an empty body stays empty.

    $ PYTHONPATH=sandbox python3 probes/example_decode.py
    payload 145 bytes, gzip stream 142 bytes
    plain            header=gzip         body= 145 B -> not_compressed
    valid            header=gzip         body= 142 B -> ok
    cut in half      header=gzip         body=  71 B -> truncated
    gzipped twice    header=gzip         body= 165 B -> double_encoded
    twice, declared  header=gzip, gzip   body= 165 B -> ok
    parse_encoding('gzip, identity') = ['gzip', 'identity']

`diagnose(header, raw)` returns codings, a verdict, the decoded length and a detail, with a
`double_encoded` verdict when one decode leaves another gzip stream. `classify(exc)` walks the
exception chain, maps the recorded messages to a cause and a fix, and names the layer from an
exception:

    $ PYTHONPATH=sandbox python3 -c "import contentcodec; print(contentcodec.classify('requests.exceptions.ContentDecodingError: Error -3 while decompressing data: incorrect header check'))"
    {'cause': 'not_compressed', 'layer': 'client decoder', 'evidence': 'incorrect header check', 'fix': 'The body was never encoded: check the server or proxy that set Content-Encoding.', 'names': []}

`sandbox/quickfix.py` is the nine-line function for a caller that only needs the common path:

    import zlib
    def decode_strict(raw: bytes, header: str | None = None) -> bytes:
        for coding in reversed([c.strip().lower() for c in (header or "").split(",") if c.strip()]):
            if not raw or coding == "identity": continue  # an empty body passes through as b""
            if coding not in ("gzip", "x-gzip", "deflate"): raise ValueError(f"{coding}: unsupported encoding")
            z = zlib.decompressobj(16 + 15 if coding in ("gzip", "x-gzip") else 15)
            raw = z.decompress(raw) + z.flush()
            if not z.eof: raise ValueError(f"{coding}: stream cut before its end marker")
        return raw

It raises `ValueError` for an unknown coding such as br or zstd instead of handing those bytes to
zlib, and raises `ValueError` when a gzip stream stops before its end marker.

## What it cannot tell you

- **One host, one kernel, one set of client versions.** Linux 6.12.123-guest-1.2 (x86_64), glibc
  2.41, CPython 3.12.16, 4 CPUs: requests 2.34.2 on urllib3 2.8.0, httpx 0.28.1, aiohttp 3.14.5 and
  curl 8.14.1. Not tested: TLS, HTTP/2, real CDNs and cloud proxies (nginx 1.26.3 ran locally, one
  configuration, section 3.2 of the article), other versions of any client, macOS and Windows, and
  codec streams cut anywhere other than at half their length. Another client version can decode
  differently.
- **The 36-cell matrix ran with no brotli or zstandard Python package.** The codec rows are a
  separate 252-run probe with three package versions on an isolated PYTHONPATH; the main matrix
  stands as recorded without them.
- **The live tests follow this host's curl.** The recorded curl is 8.14.1 with brotli and zstd; a
  runner with another curl keeps the exit-code checks but cannot reproduce a message difference.
- **The nginx probe is one configuration.** gzip on, `gzip_proxied any`, `gzip_min_length 1`, one
  worker, loopback. Other nginx directives, caches and gateways were not run.
- **A documentation quotation is not a measurement.** Every number comes from the recorded JSON;
  RFC 9110, MDN, the curl manual, the nginx gzip module page, the Python zlib documentation,
  urllib3's docs and the client source lines are quoted only to explain them, with their sha256 in
  `sources/downloads.json` and `sources/clients/manifest.json`.

Article: <https://techbobby.com/contentdecodingerror-when-the-gzip-header-and-the-body-disagree/>
