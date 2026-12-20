# curl exit code 7, 52, 56 or 35: which layer ended the request

A loopback harness that ends a connection in 62 different ways against curl 8.14.1 with
OpenSSL 3.5.10, seven runs per cell (434 runs), a `curlguard` module that maps an exit code
to the layer that stopped the transfer, and 51 pytest checks that hold the recorded results
still.

## Short answer

- **`7` - connect.** No TCP connection existed: a closed port, a refused proxy port, a missing
  `--unix-socket` path, or the connect timer on a full accept queue. A name that does not
  resolve is `6`; a whole-transfer timeout is `28`.
- **`35` - TLS handshake.** TCP connected and the handshake did not finish: a plain HTTP or SSH
  peer (`wrong version number`), a close or reset after the ClientHello, a protocol version
  alert, no shared cipher, or a TLS 1.2 server refusing a missing client certificate. A
  certificate that fails verification after the handshake is `60`; a local certificate or key
  file that cannot be loaded is `58`.
- **`52` - empty reply.** The request went out and the peer sent a FIN with nothing parseable
  back. A partial status line (`HTTP/1.1`, then close) is still `52`; completing the status
  line and closing exits `0`; a FIN after a complete status line but short of the declared
  length is `18`.
- **`56` - receive error.** A reset at any stage (before reading, after the request, mid-body),
  or a TLS 1.3 `certificate_required` alert. That alert arrives after curl's handshake has
  completed on TLS 1.3, so the same client-certificate refusal exits `56` on TLS 1.3 and `35`
  on TLS 1.2. With `-v` or `-w` the TLS 1.3 cell shifted to `55` in 5 of 20 verbose runs and
  7 of 7 write-out runs.
- **Retries.** Plain `--retry 1` did not retry `7`, `18`, `35`, `52`, `56`, `58`, `60` or `22` in
  any retry cell. `--retry-connrefused` adds `7`, and `--retry-all-errors` adds the rest.
  `--retry-all-errors` retries the permanent failures `22`, `58` and `60` mechanically;
  `curlguard.retry_plan` stops on them after the first attempt.

## What it measured

All cells run on one host over loopback: CPython 3.12.16, glibc 2.41, kernel
6.12.118-guest-1.2, 4 vCPUs, curl 8.14.1 (x86_64-pc-linux-gnu) with OpenSSL 3.5.10. Every
cell gave the same exit code and stderr text in all seven runs. The 62 cells are 5 connect,
10 TLS, 3 empty reply, 4 partial body, 5 receive error, 19 retry and 16 control cells.

| Ending | Exit | First stderr line |
|---|---:|---|
| Port closed | 7 | `Failed to connect to 127.0.0.1 port {port} after {ms} ms: Could not connect to server` |
| Hostname does not resolve | 6 | `Could not resolve host: no-such-host.invalid` |
| Accept queue full, `--connect-timeout 0.4` | 28 | `Connection timed out after {ms} milliseconds` |
| Request read, FIN | 52 | `Empty reply from server` |
| `HTTP/1.1` then FIN | 52 | `Empty reply from server` |
| Complete status line then FIN | 0 | (no stderr line) |
| `Content-Length: 100`, 10 bytes then FIN | 18 | `end of response with 90 bytes missing` |
| Chunked body cut without the last chunk | 18 | `transfer closed with outstanding read data remaining` |
| Reset before reading the request | 56 | `Recv failure: Connection reset by peer` |
| Reset after the request | 56 | `Recv failure: Connection reset by peer` |
| Reset mid-body (`cl100_half_rst`, `chunked_trunc_rst`) | 56 | `Recv failure: Connection reset by peer` |
| Plain HTTP reply on a TLS port | 35 | `TLS connect error: error:0A00010B:SSL routines::wrong version number` |
| ClientHello then close | 35 | `TLS connect error: error:0A000126:SSL routines::unexpected eof while reading` |
| TLS version gap | 35 | `TLS connect error: error:0A00042E:SSL routines::tlsv1 alert protocol version` |
| No shared cipher | 35 | `TLS connect error: error:0A000410:SSL routines::ssl/tls alert handshake failure` |
| TLS 1.3 client certificate missing | 56 | `OpenSSL SSL_read: OpenSSL/3.5.10: error:0A00045C:SSL routines::tlsv13 alert certificate required, errno 0` |
| Self-signed certificate | 60 | `SSL certificate problem: self-signed certificate` |
| `--cert` without its private key | 58 | `unable to set private key file: '{here}/certs/cert.pem' type PEM` |
| `--http2-prior-knowledge`, FIN after request | 16 | `Error in the HTTP2 framing layer` |
| Plain text reply, not HTTP/0.9 | 1 | `Received HTTP/0.9 when not allowed` |

Retry cells, seven runs each:

| Cell | Exit | Connections accepted | Stderr lines | Median |
|---|---:|---:|---:|---:|
| `retry52_default` (`--retry 1`) | 52 | 1 | 1 | 7.5 ms |
| `retry52_all` (`--retry 1 --retry-all-errors`) | 0 | 2 | 1 | 1,009.8 ms |
| `retry56_default` | 56 | 1 | 1 | 7.8 ms |
| `retry56_all` | 0 | 2 | 1 | 1,010.5 ms |
| `retry35_default` | 35 | 1 | 1 | 9.4 ms |
| `retry35_all` | 0 | 2 | 1 | 1,013.8 ms |
| `retry18_default` | 18 | 1 | 1 | 7.7 ms |
| `retry18_all` | 0 | 2 | 1 | 1,009.8 ms |
| `retry7_default` | 7 | n/a | 1 | 6.5 ms |
| `retry7_connrefused` | 7 | n/a | 2 | 1,008.8 ms |
| `retry28_default` | 28 | n/a | 2 | 1,611.1 ms |
| `retry60_default` | 60 | 1 | 5 | 16.5 ms |
| `retry60_all` | 60 | 2 | 10 | 1,024.0 ms |
| `retry22_default` | 22 | 1 | 1 | 7.7 ms |
| `retry22_all` | 0 | 2 | 1 | 1,009.8 ms |
| `retry_backoff_exhausted` (`--retry 2 --retry-all-errors`, gaps 1,002 and 2,003 ms) | 52 | 3 | 3 | 3,012.9 ms |

The accepted-connection count is recorded where the loopback server counted accepts. Closed-port
cells (`retry7_*`) and the full-queue timer cell (`retry28_default`) have no accepted connection
to count, so their cell reads `n/a`.

`results/04_tls13_alert.json` holds the TLS 1.3 alert record: 30 quoted lines from curl 8.14.1,
OpenSSL 3.5.10 and RFC 8446, the `-v` frame sequence for exit 56 and 55, and the write-out
fields. `results/05_stability.json` holds 30 more runs of each of six headline cells (180 runs)
compared with the seven-run record.

## Run it

    python3 -m pytest tests -q

    51 passed in 6.20s

The 51 checks are 43 replay tests (the module's table, parser and retry rule, every recorded
cell, the 30-run re-run and the quotation records) and 8 live loopback cells. Only `pytest`
is needed; the live cells also call the installed `curl` and `openssl` binaries.

One probe, to reproduce one part of the record:

    python3 probes/01_host.py          # curl -V, Python, kernel, manual line count and hash
    python3 probes/02_cells.py         # all 62 cells, 7 runs each (about three minutes)
    python3 probes/02_cells.py tls     # only the named groups, merged into the record
    python3 probes/03_sources.py       # verify the 16 manual quotations
    python3 probes/04_tls13_alert.py   # TLS 1.3 alert: source lines, -v trace, write-out
    python3 probes/05_stability.py     # 30 more runs of six headline cells

`probes/example_retry.sh` is the shell wrapper the retry section describes, and
`probes/example_classify.py URL` runs curl once and prints `curlguard.classify()`'s answer.

## Classify your own error

`sandbox/curlguard.py` is one file with no dependencies. `classify(code)` returns the recorded
entry for 11 exit codes (name, layer, the narrowest flag measured to retry it, whether the
failure is permanent, the next step) and an unnamed entry for anything else.

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import curlguard
    entry = curlguard.classify(52)
    print(entry)
    print(curlguard.retry_plan(52, attempts_used=1, max_attempts=3))
    print(curlguard.curl_retry_flag(52))"

    Code(code=52, name='Empty reply from server', layer='http', retried_by='--retry-all-errors', next_step='The request went out and the peer closed with no parseable response (FIN).', permanent=False)
    retry
    --retry-all-errors

`parse_attempts(stderr)` returns every `curl: (N) message` line in order, because curl writes
one per failed attempt when `--retry` is active:

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import curlguard
    print(curlguard.parse_attempts('curl: (52) Empty reply from server\ncurl: (52) Empty reply from server\n'))"

    [Attempt(code=52, message='Empty reply from server'), Attempt(code=52, message='Empty reply from server')]

## What it cannot tell you

- **Loopback only.** Every server is in the same process or on 127.0.0.1. No proxy that
  answers, IPv6, HTTP/3, real network, middlebox, macOS or Windows build, or other curl or
  OpenSSL version was measured. A production network adds idle timeouts, proxy resets and
  half-open connections with the same codes.
- **One curl build.** The exit codes and OpenSSL reason strings come from curl 8.14.1 with
  OpenSSL 3.5.10 on this host; the OpenSSL error codes in the quote strings are specific to
  that build. Exit codes and stderr text were identical across the seven runs of every cell,
  but a different curl release can change a wording or a code.
- **The TLS 1.3 client-certificate cell is timing-dependent once curl does more work.** With
  its plain arguments it exited 56 in every run; with `-v` it gave 55 in 5 of 20 runs, and
  with `-w` it gave 55 in 7 of 7 runs, because the server's alert can reach curl before
  `SSL_write`. `-v` and `-w` runs are recorded outside the 434-run count.
- **Flag combinations not run.** Table 4 of the article marks the combinations that were not
  measured, including retry cells for exit 6.
- **Durations belong to this host.** The medians and millisecond ranges are loopback timings
  from seven runs (the 30-run stability record is separate); the exit codes and messages are
  the portable part.

The JSON every figure here was rendered from, the harness, the module and the same tests are in
the article's records archive.

Article: <https://techbobby.com/curl-exit-code-7-52-56-35-which-layer-ended-the-request/>
