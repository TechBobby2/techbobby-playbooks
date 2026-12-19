# IncompleteRead vs ChunkedEncodingError: four names for one cut body

A loopback origin that ends a response body in fourteen ways, nine Python readers pointed at it, and
the exception class, message and byte count each one produced over 630 recorded calls.

## Short answer

- **`IncompleteRead`** (`http.client`) — the body stopped before the `Content-Length` or before the
  terminal chunk. `.partial` holds the bytes that did arrive (400 on a 1,000-byte body cut at 400)
  and `.expected` the declared length, so this class alone is enough to answer "how much do I have".
- **`ChunkedEncodingError`** (requests) — requests raises this name for a `Content-Length` body too,
  because the choice is made where the framing is already gone. Catching it does not mean the response
  was chunked.
- **`RemoteProtocolError`** (httpx) — h11's error class for both a cut body and a broken chunk frame.
  A reset renames it to `ReadError`, so a handler on `RemoteProtocolError` never sees the reset case.
- **`ClientPayloadError`** (aiohttp) — every cut body, every reset, and a body that stops after a
  chunk: one class where the other stacks use two or three. A bad chunk-size line arrives as
  `ClientResponseError` instead.
- **A short body and no exception** (`http.client` `read(64)` in a loop, or requests buffered) — the
  reader returns what it got and says nothing. Check `response.length` against the `Content-Length`
  header, or read the declared length yourself, before trusting a short body.

What to do about it: a body that ended early never tells you whether the server acted on the request,
so the method decides. `GET`, `HEAD`, `OPTIONS`, `TRACE`, `PUT` and `DELETE` can be repeated; a `POST` or
`PATCH` can be repeated only when a key the server honours is in hand, and otherwise the answer is no.
A broken chunk frame and a cut stream raise the same class in the standard library
(`framing_ambiguous`), and that cell is never retried rather than guessed at.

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

## Classify your own error

`truncation.classify()` takes one caught exception and returns a `Reading`: the event it names, the
class chain it read, the bytes it counted and where the count came from, and the retry verdict with
its reason. One line per case, run against this build:

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox')
    from http.client import IncompleteRead
    import truncation
    print(truncation.classify(IncompleteRead(b'x' * 400, 1000)))
    print(truncation.classify(IncompleteRead(b'x' * 400, 1000), method='POST'))
    print(truncation.classify(IncompleteRead(b'')))"

    Reading(kind='short_body', classes=('IncompleteRead',), partial=400, retry='safe', reason='GET can be repeated without a second effect', notes=(), counted_by='exception')
    Reading(kind='short_body', classes=('IncompleteRead',), partial=400, retry='no', reason='POST may already have run on the server', notes=(), counted_by='exception')
    Reading(kind='framing_ambiguous', classes=('IncompleteRead',), partial=0, retry='no', reason='this stack files a broken chunk frame and a cut stream as one exception', notes=('a broken chunk frame and a stream that ended here raise the same exception',), counted_by='exception')

The same exception, read three ways: the bytes that arrived, whether a repeat is allowed, and whether
the count was measured or missing (`counted_by='none'` with `partial=None` means no stack reported one,
which is not the same fact as zero). `truncation.decide(kind, method, idempotency_key)` gives the same
retry answer without an exception, if you only have a log line:

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import truncation
    print(truncation.decide('short_body', 'POST'))
    print(truncation.decide('framing_ambiguous', 'GET'))"

    ('no', 'POST may already have run on the server')
    ('no', 'this stack files a broken chunk frame and a cut stream as one exception')

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    48 passed in 3.0s

The tests open loopback sockets and bind a port per run, so run them on a throwaway machine or in
a container.

`tests/test_truncation.py` reads `results/02_matrix.json` and `results/07_findings.json`: the last
test re-classifies all 126 recorded cells with the shipped rule, so a change to the module that no
longer matches the record fails there. Thirty of the 48 tests use a loopback Origin server and call
http.client, requests, httpx and aiohttp against it with the pinned versions; the other 18 tests
replay the record and pure functions. Rerunning a probe is what re-measures the matrix.

## What it cannot tell you

- Loopback, plaintext HTTP/1.1, one request per connection, no proxy. TLS `close_notify`, HTTP/2
  stream resets, CDN and proxy truncation, and connection reuse are out of scope; each changes
  which layer notices the end of the body.
- Python 3.12.16 only, with requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, h11 0.16.0 and aiohttp
  3.14.5. Class names and messages from another minor version are not covered by these records.
- A byte count is `None` when no stack reported one, which is a different fact from a measured
  zero. `.partial` holds bytes on the standard library's class and an int on urllib3's.
- The framing rule for h11 is one message pattern, because httpx keeps a single class for every
  remote protocol error. If h11 rewords that message, the tests fail rather than the service.
- It can say that a body ended early; it cannot say whether the server acted on the request. That is
  why `retry='with_key'` is its own verdict instead of a quiet yes.

`results/` holds the matrix every figure came from (630 calls, five runs per cell), the retry grid
and the per-cell findings. The article's archive has the same JSON with the probes, the RFC and
library quotations, and a CSV of the matrix:
<https://techbobby.com/wp-content/uploads/2026/12/http-truncation-records-v6.zip>.

Article: <https://techbobby.com/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/>
