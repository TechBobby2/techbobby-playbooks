# SSL: WRONG_VERSION_NUMBER — when HTTPS reaches a plain-text port

One failed handshake read through 42 fork-isolated greeting cells, ten clients and nine
server-side cells, five runs each on one Linux host, plus the `wvn.py` module that names the
gate behind `ssl.SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number`.

Article: <https://techbobby.com/ssl-wrong-version-number-https-to-plain-text-port/>

## Short answer

- **The error is decided on the first five bytes, before any certificate.** OpenSSL reads byte
  one as a record type, bytes two and three as a version and bytes four and five as a length.
  On the first record the version's high byte must be 3 (`0x03xx`). If it is not, the same five
  bytes are compared with nine HTTP literals (`GET `, `POST `, `HEAD `, `PATCH`, `OPTIO`,
  `DELET`, `TRACE`, `PUT `, `CONNE`): a method becomes `SSL_R_HTTP_REQUEST`, `CONNE` becomes
  `SSL_R_HTTPS_PROXY_REQUEST`, and anything else becomes `WRONG_VERSION_NUMBER`. No
  certificate is sent or verified.
- **42 cells x 5 runs gave 20 WRONG_VERSION_NUMBER, 8 HTTP_REQUEST, 6 UNEXPECTED_MESSAGE,
  3 UNEXPECTED_EOF_WHILE_READING, 2 SSLV3_ALERT_HANDSHAKE_FAILURE,
  1 TLSV1_ALERT_PROTOCOL_VERSION, 1 HTTPS_PROXY_REQUEST and 1 TimeoutError**, every cell
  identical in 5 of 5 runs. The twelve plain-text greetings (nginx 497 page, HTTP 301 and 200,
  `SSH-2.0`, `220 SMTP`, `220 FTP`, `+OK POP3`, IMAP OK, Redis `-ERR` and `+PONG`, MySQL
  protocol 10, memcached `ERROR`) all answer with bytes that are not a TLS record header: the
  version pair is not `0x03xx`. The nginx page's first five bytes are `HTTP/` (`48 54 54 50
  2f`), read as version `0x5454`.
- **A record version starting with 0x03 turns WRONG_VERSION_NUMBER into another reason.**
  Handshake records with version `0x0301`, `0x0303` or `0x0305` gave `UNEXPECTED_MESSAGE`;
  `0x0200`, `0x0000`, the SSLv2 ClientHello header `80 2e 01 03 01` and five zero bytes stayed
  `WRONG_VERSION_NUMBER`. An alert record `15 03 03 00 02` with body `02 28` gave alert 40
  (`SSLV3_ALERT_HANDSHAKE_FAILURE`) and with body `02 46` alert 70
  (`TLSV1_ALERT_PROTOCOL_VERSION`). Closing after the ClientHello, sending one byte or four
  bytes gave `SSLEOFError` (`errno` 8); 250 ms of silence gave `TimeoutError` at `_ssl.c:994`.
- **Ten clients, curl and openssl s_client included, print the same reason.** curl 8.14.1 exits
  35 with `curl: (35) TLS connect error: error:0A00010B:SSL routines::wrong version number`;
  openssl s_client exits 1 with `error:0A00010B:SSL routines:tls_validate_record_header:wrong
  version number:../ssl/record/methods/tlsany_meth.c:77`, having read 5 bytes and written 1,550.
- **The mirror holds on the server side.** A Python TLS listener that reads a plaintext
  `GET / HTTP/1.1` or `POST /login HTTP/1.1` raises `HTTP_REQUEST`; a plain HTTP response line
  or an SSH banner gives `WRONG_VERSION_NUMBER`; an immediate close gives
  `UNEXPECTED_EOF_WHILE_READING`; 350 ms of silence gives `TimeoutError` (`_ssl.c:994`). TLS 1.3
  and TLS 1.2 clients negotiate; a TLS 1.2-only client against a TLS 1.3-minimum server gives
  the server `UNSUPPORTED_PROTOCOL` and the client alert 70.
- **A version mismatch after the first record is alert 70 and `[SSL] record layer failure`.**
  A `0303` handshake record followed by a `0200` record makes the client write
  `15 03 03 00 02 02 46` (alert 70) and CPython raise `ssl.SSLError: [SSL] record layer failure
  (_ssl.c:1011)` with reason `None`, library `SSL`, errno 1; openssl s_client reads 14 bytes
  and prints `0A00010B` at `tlsany_meth.c:81`, then `0A000139` record layer failure at
  `rec_layer_s3.c:698`. A valid `0303` second record is the control
  (`UNEXPECTED_EOF_WHILE_READING`, no alert).
- **A plain HTTP request to an HTTPS listener is the mirror case.** nginx answers it with its
  internal 497 page (HTTP 400, title `400 The plain HTTP request was sent to HTTPS port`); a
  ClientHello to a plain listener gets the ordinary `400 Bad Request` page. Both begin
  `HTTP/`, so the TLS client sees `WRONG_VERSION_NUMBER` either way. The 497 page here is the
  byte string from nginx 1.27.0 source; no nginx binary ran in this lab.

## Run it

    python3 -m pytest tests -q

    23 passed in 0.56s

No third-party packages: the module and the tests use the standard library, and Python 3.12 is
enough. The tests replay the recorded JSON under `results/`, verify every quotation in
`sources/`, exercise `wvn.py` and run its CLI in child interpreters (`--text`, `--json`, a
curl error line). The probes under `probes/` are the harness that produced the records; they
need Linux x86-64, OpenSSL 3.x, curl and openssl on PATH, and requests and httpx for
`probes/03_clients.py`.

## Classify an SSLError you already have

`sandbox/wvn.py` is standard library only: `record_header()` reads the first five bytes,
`from_text()` rebuilds an `ssl.SSLError` from a Python log line or a curl / openssl error line,
`reason_of()` returns the reason mnemonic, `gate()` maps the reason to one of 10 gates and
`explain()` returns the class, library, errno, reason, message, parsed header and action.

    $ python3 sandbox/wvn.py
    WRONG_VERSION_NUMBER: gate plain-text-port
    HTTP_REQUEST: gate http-request
    HTTPS_PROXY_REQUEST: gate https-proxy-request
    UNEXPECTED_EOF_WHILE_READING: gate unexpected-eof

    $ python3 sandbox/wvn.py --text "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)" --hex "48 54 54 50 2f"
    WRONG_VERSION_NUMBER: gate plain-text-port - the peer answered with HTTP: the port speaks plain HTTP. ...

    $ python3 sandbox/wvn.py --text "curl: (35) TLS connect error: error:0A00010B:SSL routines::wrong version number" --hex "48 54 54 50 2f"
    WRONG_VERSION_NUMBER: gate plain-text-port - the peer answered with HTTP: the port speaks plain HTTP. ...

`--json` prints one dictionary (header included); `--hex` takes the first bytes the peer sent.
With first bytes `SSH-2` the action names another protocol and its own client instead of
`http://`; with `0x03xx` first bytes a `WRONG_VERSION_NUMBER` becomes `unexpected-message`.
A curl or openssl line that carries `error:0A00010B` or the words `wrong version number` is
read as `WRONG_VERSION_NUMBER` (the code is kept in `.openssl_code`).

## What it measured

Host: Linux `6.12.123-guest-1.2`, x86-64, 4 CPUs, glibc 2.41, uid 1000, CPython 3.12.16, OpenSSL
3.5.10 (Python `ssl`, curl 8.14.1 and the openssl CLI), requests 2.34.2, urllib3 2.8.0,
httpx 0.28.1. Loopback only.

| Group | Cells | What it holds |
|---|---:|---|
| Plain-text greetings | 12 | nginx 497 page, HTTP 301 and 200, SSH-2.0, 220 SMTP, 220 FTP, +OK POP3, IMAP OK, Redis -ERR and +PONG, MySQL protocol 10, memcached ERROR |
| HTTP request lines | 11 | GET, POST, HEAD, PUT, DELETE, OPTIONS, PATCH, TRACE, CONNECT, lowercase get, GET/ without the space |
| Framing records | 14 | handshake 0301/0303/0305, application_data, change_cipher_spec, 0200/0000, SSLv2 ClientHello header, five zero bytes, echoed ClientHello, alert 40 and 70 with 0303, alert 40 with 0200, alert 40 with 0301 |
| Short or silent ports | 5 | close after ClientHello, 1 byte, 4 bytes, 5 bytes, 250 ms timeout |
| Clients | 10 | ssl.SSLContext.wrap_socket (verify off), create_default_context (verify on), minimum TLSv1.3, http.client.HTTPSConnection, urllib.request.urlopen, requests.get, httpx.get, asyncio.open_connection, curl -sS, openssl s_client |
| Server-side cells | 9 | plain GET and POST, HTTP response, SSH banner, immediate close, silence, TLS 1.3 and TLS 1.2 controls, version mismatch |
| After-first-record cells | 5 | 0200 record after 0303 (client and openssl s_client), valid 0303 control, TLS 1.2 server with 0301 record, 0301 alert record |

- Spread pass (the latency standard: 10 cells x 5 sessions x 5 runs = 250 values, median µs
  with min to max): SSH banner 259.07 (241.17 to 309.04), five zero bytes 260.08 (225.15 to
  370.64), alert 40 261.63 (236.27 to 452.65), GET / HTTP/1.1 265.71 (225.57 to 357.60), close
  after ClientHello 268.77 (238.27 to 352.59), 220 SMTP 270.84 (226.47 to 406.12), record
  version 0200 271.30 (242.75 to 344.11), alert 70 274.23 (236.34 to 319.45), HTTP/1.1 400 page
  278.93 (242.10 to 391.61), handshake record 0303 garbage 291.02 (246.93 to 419.12). A
  separate microbenchmark pass (10 cells x 5 sessions x 9 rounds = 450 values) is reference
  only and never mixed with these: explain() 2.79 µs, from_text() 1.01 µs, gate() 0.94 µs,
  record_header() 0.78 µs.
- Quick fix: two 24-line scripts differing on line 18 only (`HTTPSConnection` becomes
  `HTTPConnection`); before prints `SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number
  (_ssl.c:1011)`, after prints `200 ok`, 5 of 5 runs each.
- `results/` holds the probe records (`01_host`, `02_greetings`, `03_clients`, `04_server_side`,
  `05_spread`, `06_sources`, `07_module`, `08_quickfix`, `10_snippets`, `12_timing`,
  `14_after_first`); `sources/` holds the 17 documentation passages (Python 3.12 docs, OpenSSL
  3.5 docs, nginx docs, RFC 8446, RFC 5246, libcurl errors, curl man page) and 25 OpenSSL 3.5.10,
  CPython 3.12.16 and nginx 1.27.0 source line ranges with `downloads.json` (sha256) — 42
  verified quotations in all.

## What it cannot tell you

- One host, one OpenSSL build (3.5.10), one CPython (3.12.16) and a loopback lab. Another
  kernel, OpenSSL build or CPython patch level, a real nginx daemon, TLS 1.0/1.1-only peers,
  client certificates or mTLS, QUIC, Windows or macOS and production load were not measured.
- The nginx 497 page and the ordinary 400 page are emulated from nginx 1.27.0 source bytes;
  no nginx binary ran.
- The server-side certificate is self-signed and was generated locally; no certificate is
  verified in the greeting cells except one `ssl_verified` client cell, which fails before
  verification for the same reason.
- The latency numbers describe refused handshakes on an idle VM and are not a benchmark.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
OpenSSL 3.5.10 / CPython 3.12.16 / nginx 1.27.0 source extracts under `sources/` are
third-party material kept for quotation checks, outside the MIT license; see the repository
`THIRD_PARTY.md`.
