# IncompleteRead vs ChunkedEncodingError: four names for one cut body

A loopback origin that ends a response body in fourteen ways, nine Python readers pointed at it,
and the exception class, message and byte count each one produced over 630 recorded calls.

Article: <https://techbobby.com/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    48 passed in 3.0s

The tests open loopback sockets and bind a port per run, so run them on a throwaway machine or in
a container.

`tests/test_truncation.py` reads `results/02_matrix.json` and `results/07_findings.json`: the last
test re-classifies all 126 recorded cells with the shipped rule, so a change to the module that no
longer matches the record fails there.

## The module, on its own

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox')
    from http.client import IncompleteRead
    import truncation
    print(truncation.classify(IncompleteRead(b'x' * 400)).kind)
    print(truncation.classify(IncompleteRead(b'')).kind)
    print(truncation.decide('short_body', 'POST'))"

    short_body
    framing_ambiguous
    ('no', 'POST may already have run on the server')

`IncompleteRead` keeps the bytes it read on `.partial`. A chunked body that stopped after two
chunks carries 300 bytes there; a chunk-size line that failed before any body byte carries none.
The second case is the one the module refuses to name, because the standard library raises the
same class for a broken frame and for a stream that ended where a frame should start.

## What it measured

One class per cell, for the four buffered readers, on a 1,000-byte body cut at 400:

| Ending | `http.client` `read()` | requests | httpx | aiohttp |
|---|---|---|---|---|
| Content-Length cut, FIN | `IncompleteRead` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Content-Length cut, reset | `ConnectionResetError` | `ChunkedEncodingError` | `ReadError` | `ClientPayloadError` |
| Body stalls, no close | `TimeoutError` | `ConnectionError` | `ReadTimeout` | `TimeoutError` |
| No terminal chunk | `IncompleteRead`, 300 bytes in `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientPayloadError` |
| Bad chunk-size line | `IncompleteRead`, empty `.partial` | `ChunkedEncodingError` | `RemoteProtocolError` | `ClientResponseError` |

requests raises the chunked name for a `Content-Length` body as well, because the choice is made
where the framing is already gone. The reset renames httpx's class from the protocol error to the
transport error, so a handler on `RemoteProtocolError` never sees it.

Bytes still in the caller's hand, length cut at 400 of 1,000 and chunk cut at 200 of 500:

| Reader | Length cut | Chunk cut |
|---|---|---|
| `http.client` `read()` | 400, on the exception | 200, on the exception one level down |
| `http.client` `read(64)` loop | 400, no exception raised | 192, then an exception |
| requests, buffered | none | 200, on a chained exception |
| requests, streamed | 384 | 192 |
| httpx, streamed | 400 | 200 |
| aiohttp, streamed | 400 | 200 |

`read(64)` returning a short body without raising is in the CPython source as a compatibility
choice (`http/client.py`, the branch below `self.fp.read(amt)`), so no version bump fixes it. Check
`response.length` against the header, or read the declared length.

No retry configuration sent a second request. With `Retry(total=2)` on the requests adapter and
`HTTPTransport(retries=2)` on httpx, all 40 cells arrived at the origin exactly once: 20 cells with
a policy set, 20 left at the library defaults. The body failure happens after the retry object has
returned, so the retry has to be the caller's, and whether a repeat is safe is decided by the
method, not by the exception.

## Limits

- Loopback, plaintext HTTP/1.1, one request per connection, no proxy. TLS `close_notify`, HTTP/2
  stream resets, CDN and proxy truncation, and connection reuse are out of scope; each changes
  which layer notices the end of the body.
- Python 3.12.16 only, with requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0 and aiohttp
  3.14.5. Class names and messages from another minor version are not covered by these records.
- A byte count is `None` when no stack reported one, which is a different fact from a measured
  zero. `.partial` holds bytes on the standard library's class and an int on urllib3's.
- The framing rule for h11 is one message pattern, because httpx keeps a single class for every
  remote protocol error. If h11 rewords that message, the tests fail rather than the service.

## Records

`results/` holds the matrix every figure came from (630 calls, five runs per cell), the retry grid
and the per-cell findings. The article's archive has the same JSON with the probes, the RFC and
library quotations, and a CSV of the matrix:
<https://techbobby.com/wp-content/uploads/2026/12/http-truncation-records-v6.zip>.
