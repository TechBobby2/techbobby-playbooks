# JSONDecodeError: Expecting value: line 1 column 1 (char 0) — the body, not the JSON

Python's `json` module raises this one sentence for an HTML error page, an empty body, a
pasted HTTP response, gzip bytes and a real document with a typo at char 0. This playbook
measures what `json.loads`, three HTTP clients and three server routes do with 25 bodies
(25 cells x 7 runs = 175 runs) on Linux 6.12.123-guest-1.2 (x86_64) with glibc 2.41 and
CPython 3.12.16: httpx 0.28.1, requests 2.34.2, fastapi 0.162.7 on starlette 1.10.0 and
pydantic 2.14.3, flask 3.1.3, plus uvicorn 0.54.0 and gunicorn 27.0.1 for the recorded
loopback and host rows. Beside the body matrix sit 14 byte payloads, 36 client cells
(3 clients x 12 responses served from 127.0.0.1), 21 in-process server cells and 2
loopback uvicorn cells, 9 stream cells, 7 position cells, 5 byte-offset cases, 4 Flask
debug cells, 9 timing cells (3 sessions x 15 batched rounds) and one recorded `load_json`
log line for a BOM response (7 runs). `sandbox/jsonfail.py` turns the body behind a
failure into one log line. 42 pytest checks hold the records.

## Short answer

- **The message names where the parser stopped, not why the body is wrong.** 20 of the
  25 bodies raised; 10 carried `Expecting value` and 7 failed at char 0 — empty bodies,
  HTML pages, plain text, a pasted HTTP response and gzip bytes all land there.
- **Bytes and text take different parse paths.** `json.loads(bytes)` calls
  `detect_encoding` and strips a UTF-8 BOM; `json.loads(str)` refuses the same BOM with
  `Unexpected UTF-8 BOM (decode using utf-8-sig)`. httpx 0.28.1 parses
  `response.content` (bytes) while requests 2.34.2 parses `response.text` when a charset
  is set, so the two disagree on the BOM, latin-1 and UTF-16 responses.
- **`pos`, `colno` and `char` count characters, not bytes.** A Korean body's char 20 is
  byte 24; an emoji body's char 15 is byte 18. After `json.loads(bytes)` decodes first,
  the raw byte offset also needs the codec and the BOM: a broken UTF-8 BOM body stops at
  char 6 but byte 9, a UTF-16-LE body at char 6 but byte 12, a UTF-16 body with a BOM at
  byte 14, and a Korean UTF-16 body at char 20 but byte 40.
- **The server code decides the status.** A FastAPI model route answers `422 json_invalid`
  with `loc` `("body", e.pos)`; a raw `await request.json()` lets the exception escape
  into `500 text/plain Internal Server Error`; Flask `request.get_json()` answers
  `400 text/html`. With `app.debug = True` the Flask status stays 400 `text/html` and only
  the description sentence changes to the parser's message.
- **The cost follows where the error sits.** A refusal at char 0 returns in 0.0018 ms on
  a 1,129,781-character body; the trailing-comma variant at the last character costs
  7.9599 ms (median; p95 8.3742, range 7.5682 to 8.8101) against 7.6134 ms for the valid
  parse. Cap the body size before parsing.
- **Python 3.13 names the trailing comma itself.** `{ "a": 1, }` raises
  `Illegal trailing comma before end of object` at the comma in 3.13 (release notes,
  gh-113149); 3.12 reports `Expecting property name enclosed in double quotes` at char 8.
  That row is quoted, not measured here: this host runs 3.12.16.

## What it measured

The 25 body cells, seven runs each (all 25 cells agreed in 7/7 runs; 16 of them are in
the article's Table 3):

| Body | json.loads(str) raises | line:col | char |
|---|---|---:|---:|
| `""` — empty body | `Expecting value` | 1:1 | 0 |
| `"   "` — three spaces | `Expecting value` | 1:4 | 3 |
| `" \n  "` — space, newline, spaces | `Expecting value` | 2:3 | 4 |
| `<!DOCTYPE html>…` 502 page | `Expecting value` | 1:1 | 0 |
| `\n<!DOCTYPE html>…` | `Expecting value` | 2:1 | 1 |
| `"Bad Gateway"` | `Expecting value` | 1:1 | 0 |
| `HTTP/1.1 200 OK\r\n…\r\n\r\n{…}` | `Expecting value` | 1:1 | 0 |
| `{'a': 1}` | `Expecting property name enclosed in double quotes` | 1:2 | 1 |
| `{"a": 1,}` | `Expecting property name enclosed in double quotes` | 1:9 | 8 |
| `{"a": 1` | `Expecting ',' delimiter` | 1:8 | 7 |
| `{"a": "val` | `Unterminated string starting at` | 1:7 | 6 |
| `{"a":1}\n{"b":2}` | `Extra data` | 2:1 | 8 |
| `1,2` | `Extra data` | 1:2 | 1 |
| `"\ufeff{"a": 1}"` — U+FEFF first | `Unexpected UTF-8 BOM (decode using utf-8-sig)` | 1:1 | 0 |
| `{"city": "서울", "x": }` | `Expecting value` | 1:21 | 20 |
| `{"emoji": "😀", }` | `Expecting property name enclosed in double quotes` | 1:16 | 15 |
| `{"a":1}\r\n{"b":2}` | `Extra data` | 2:1 | 9 |
| `NaN` | ok -> `nan` | — | — |

The rest of the 25: `null` parses to `None`; `Infinity` parses to `inf`;
`  {"a":1}` parses; `{"a":1} garbage` raises `Extra data` at char 8; `{"a":1}\n` parses;
`data: {"id": 1}` raises `Expecting value` at char 0; `\x1f\x8b\x08\x00{}` read as text
raises `Expecting value` at char 0.

The 14 byte payloads (`json.loads(bytes)`):

| Payload | detect_encoding | Outcome |
|---|---|---|
| UTF-8 | `utf-8` | ok |
| UTF-8 with BOM | `utf-8-sig` | ok |
| UTF-16 with BOM | `utf-16` | ok |
| UTF-16-LE, no BOM | `utf-16-le` | ok |
| UTF-16-BE, no BOM | `utf-16-be` | ok |
| UTF-32 with BOM | `utf-32` | ok |
| UTF-32-LE, no BOM | `utf-32-le` | ok |
| latin-1 (é = e9) | `utf-8` | `UnicodeDecodeError` at byte 13 |
| cp949 Korean | `utf-8` | `UnicodeDecodeError` at byte 10 |
| gzip stream (1f 8b 08 00) | `utf-8` | `UnicodeDecodeError` at byte 1 |
| `b""` | `utf-8` | `Expecting value` at char 0 |
| ASCII JSON + NUL byte | `utf-8` | `Extra data` at char 12 |
| UTF-8 BOM only (3 bytes) | `utf-8-sig` | `Expecting value` at char 0 |
| `{"city": "\xe9"}` | `utf-8` | `UnicodeDecodeError` at byte 10 |

The 12 responses served from 127.0.0.1 in three clients (36 cells, 7 runs each):

| Response | httpx 0.28.1 | requests 2.34.2 | urllib |
|---|---|---|---|
| 200 application/json `{"ok": true}` | ok | ok | ok |
| 502 text/html 502 page | `Expecting value` (1:1) | `Expecting value` (1:1) | `HTTPError` |
| 200 text/html sign-in page | `Expecting value` (1:1) | `Expecting value` (1:1) | `Expecting value` (1:1) |
| 200 application/json, empty | `Expecting value` (1:1) | `Expecting value` (1:1) | `Expecting value` (1:1) |
| 204 application/json, no body | `Expecting value` (1:1) | `Expecting value` (1:1) | `Expecting value` (1:1) |
| 200 application/json, UTF-8 BOM | ok | `Unexpected UTF-8 BOM` (1:1) | ok |
| 200 application/json; charset=latin-1 | `UnicodeDecodeError` | ok | `UnicodeDecodeError` |
| 200 text/plain, valid JSON | ok | ok | ok |
| 200 application/json, `{"ok": tru` | `Expecting value` (1:8) | `Expecting value` (1:8) | `Expecting value` (1:8) |
| 200 application/json, `…}<!-- -->` | `Extra data` (1:13) | `Extra data` (1:13) | `Extra data` (1:13) |
| 200 application/json, UTF-16 | ok | `Expecting value` (1:1) | ok |
| 200 text/html, Korean page | `Expecting value` (1:1) | `Expecting value` (1:1) | `Expecting value` (1:1) |

The 21 in-process server cells (3 routes x 7 bodies; FastAPI's test client and Flask's
test client, no socket):

| Body sent | FastAPI model /items | FastAPI raw /raw | Flask get_json() |
|---|---|---|---|
| `{"name": "x"}` + json | 200 | 200 | 200 |
| `{"name":  + json` | 422 `json_invalid`, loc body.9 | 500 text/plain (Internal Server Error) | 400 text/html |
| `""` + json | 422 `missing`, loc body | 500 text/plain | 400 text/html |
| `{"name": "x"}` + text/plain | 422 `model_attributes_type` | 200 | 415 text/html |
| `null` | 422 `model_attributes_type` | 500 (demo handler `list(None)` after a valid parse) | 200 |
| `[]` | 422 `model_attributes_type` | 200 | 200 |
| `{"name": 5}` | 422 `string_type`, loc body.name | 200 | 200 |

The two loopback cells repeat the invalid body on uvicorn 0.54.0 over 127.0.0.1, 7 runs
each, and match the in-process row: 422 `json_invalid` at `body.9` with context
`Expecting value`, and 500 text/plain with the body `Internal Server Error`.

The byte-offset cases (`json.loads(bytes)` decodes first, so the offset needs the codec
and the BOM it removed):

| Case | char pos | UTF-8 formula says | raw byte offset | codec, BOM |
|---|---:|---:|---:|---|
| broken UTF-8 BOM body | 6 | 6 | 9 | utf-8, 3 |
| UTF-16-LE body | 6 | 6 | 12 | utf-16-le, 0 |
| UTF-16 body with BOM | 6 | 6 | 14 | utf-16, 2 |
| Korean UTF-16-LE body | 20 | 24 | 40 | utf-16-le, 0 |
| emoji UTF-16-LE body | 15 | 18 | 32 | utf-16-le, 0 |

The 9 timing cells (median ms; 3 sessions x 15 batched rounds):

| Size | valid | broken at last char | HTML, error at char 0 |
|---|---:|---:|---:|
| small (31,781 chars) | 0.1832 | 0.1930 | 0.0018 |
| medium (269,781 chars) | 1.5132 | 1.5659 | 0.0018 |
| large (1,129,781 chars) | 7.6134 | 7.9599 | 0.0018 |

The 4 Flask debug cells: `app.debug` off and on both answer 400 text/html; off carries the
generic sentence, on carries `Failed to decode JSON object: Expecting value: line 1 column
10 (char 9)` (empty body: char 0).

The 9 stream cells: a 4-line JSON Lines stream parsed one line at a time reports line 3's
cut as `Expecting value` at 1:8, char 7; parsed whole it reports `Extra data` at 2:1,
char 10. An SSE line `data: {"id": 1}` raises `Expecting value` at char 0.
`JSONDecoder.raw_decode` raw-decodes concatenated values from 0 and 8 (ends 8 and 16) and
reports the third stop at absolute char 22.

## Run it

    python3 -m pytest tests -q

    42 passed in 1.34s

The 42 checks are 37 replay tests (the jsonfail module against every recorded cell, the
records, the 20 quotations, the quick-fix snippet and `peek(r)`) and 5 live cells in
`tests/test_live.py` that start a loopback HTTP server and call httpx and requests against
five recorded responses; `tests/test_quickfix.py` runs its BOM and UTF-16 case against a
local server as well.
`requirements.txt` pins pytest 8.3.4, httpx 0.28.1, requests 2.34.2, fastapi 0.162.7,
starlette 1.10.0, pydantic 2.14.3, flask 3.1.3, uvicorn 0.54.0 and gunicorn 27.0.1.

    python3 probes/01_host.py          # interpreter, library versions, locale
    python3 probes/02_bodies.py        # 25 body cells x 7 runs
    python3 probes/03_encodings.py     # 14 byte payloads and the codec chosen
    python3 probes/04_clients.py       # 36 cells: httpx, requests, urllib
    python3 probes/05_servers.py       # 21 cells: fastapi x2 and flask
    python3 probes/06_streams.py       # 9 cells: JSON Lines, SSE, raw_decode
    python3 probes/07_positions.py     # 7 cells: char index vs byte offset
    python3 probes/08_timing.py        # 9 timing cells x 3 sessions x 15 rounds
    python3 probes/09_sources.py       # verify the 20 quotations (9 docs + 11 source lines)
    python3 probes/11_example.py       # record jsonfail.py output for the article example
    python3 probes/12_loopback.py      # 2 cells: the FastAPI invalid body over uvicorn
    python3 probes/13_byte_offset.py   # 5 cells: raw byte offset of a BOM and UTF-16 body
    python3 probes/14_flask_debug.py   # 4 cells: Flask get_json() with debug off and on
    python3 probes/15_quickfix_log.py  # the load_json log line for the BOM response
    python3 probes/00_download_sources.py # re-fetch the docs and copy installed sources (network)

## Diagnose it

`sandbox/jsonfail.py` is standard library only. `classify(body)` names a body by its
first bytes (empty, white, bom, gzip, html, json, text, binary); `source_encoding(raw)`
returns the codec `json.loads(bytes)` decodes with and the BOM length it removes;
`byte_offset(text, pos, encoding="utf-8", bom_bytes=0)` converts the character index to
an offset in the original body (with `surrogatepass`, so an unpaired surrogate before
the stop does not replace the JSONDecodeError); `locate` and `excerpt` count and mark the
stop; `diagnose` returns a JSON-serialisable report; `describe(..., error=exc)` renders
it as one line and logs the exception the caller caught.

    $ python3 sandbox/jsonfail.py --status 502 --content-type text/html < body.html
    502 text/html | 108 bytes | html | Expecting value at line 1, column 1 (char 0, byte 0) | <<HERE>><!DOCTYPE html><html><he
    kind=html bytes=108 line=1 column=1 char=0 byte_offset=0
    preview: <!DOCTYPE html><html><head><title>502 Bad Gateway</title></h

The exit code is 1 when the body did not parse and 0 when it did. A Korean body prints
the char and raw byte offset side by side:

    $ python3 sandbox/jsonfail.py --status 200 --content-type application/json < korean.json
    200 application/json | 25 bytes | json | Expecting value at line 1, column 21 (char 20, byte 24) | {"city": "서울", "x": <<HERE>>}
    kind=json bytes=25 line=1 column=21 char=20 byte_offset=24
    preview: {"city": "서울", "x": }

`sandbox/quickfix.py` is the ten-line wrapper around `describe`: it catches any
`ValueError` (JSONDecodeError and UnicodeDecodeError are both), logs the line with the
exception the client raised, and re-raises. For a BOM response requests raises on the
decoded text while the bytes still parse, so the line says `client raised` and `bytes
parse` rather than valid JSON:

    response.json() failed: 200 application/json | 15 bytes | bom | client raised JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0) | bytes parse: {'ok': True}

(`probes/15_quickfix_log.py` records this line across 7 runs against a local server.)
`sandbox/peek.py` prints `status_code`, `content-type`, the byte count and the first 100
bytes of a response object you already have — `peek(r)`, no new request; it works the
same for a POST, an authenticated call or an intermittent 502.

## What it cannot tell you

- **One host, one kernel, one CPython.** Linux 6.12.123-guest-1.2 (x86_64), glibc 2.41,
  CPython 3.12.16, 4 vCPUs, UTF-8 mode 0 with locale C.UTF-8. No proxy or CDN error page,
  no HTTP/2, no Windows or macOS, no codecs beyond latin-1 and cp949, no chunk boundary
  inside a streamed body.
- **The 21 server cells are in-process test-client calls.** No socket, no server process,
  no reverse proxy. The two loopback cells put only the FastAPI invalid body on a real
  uvicorn socket; gunicorn, a proxy and a CDN were not put in front of it. The raw-null
  500 is the demo handler calling `list(None)` after a valid parse, not a JSON error.
- **The timing figures belong to this host.** Each is a median of 45 batched rounds from
  three sessions (15 each), with p95 and min-max in `results/08_timing.json`. The smallest
  clock step seen was 80 ns; a char-0 refusal at 0.0018 ms is about 22 times that step,
  which is why those rows time a batch and divide.
- **A documentation quotation is not a measurement.** Every number comes from the recorded
  JSON; the saved documentation pages and installed source lines under `sources/` are
  quoted to explain them, with sha256 in `sources/downloads.json` and
  `sources/clients/manifest.json`. The Python 3.13 message is quoted from the release
  notes (gh-113149), not measured here.
- **`results/10_preexisting.json`** is the overlap check against the published posts
  (87 posts at the time, no core hit, no slug or title collision); its probe is not part
  of this folder because it reads the site's WordPress credential from the environment.

Article: <https://techbobby.com/jsondecodeerror-expecting-value-line-1-column-1-char-0/>
