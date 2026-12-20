# SSL: SSLV3_ALERT_HANDSHAKE_FAILURE — alert 40, five causes, one name

Eighteen in-process cells and four OpenSSL CLI cells, five runs each on loopback with a recording
TCP relay between client and server, and a classifier that turns the exception into the alert
number, the cause class and the checks that separate the causes.

## Short answer

- **Alert 40 has five causes and one name.** `handshake_failure` (40) reached the client from a
  TLS 1.2 cipher mismatch, a TLS 1.3 ciphersuite mismatch, a TLS 1.3 signature-algorithm mismatch,
  a missing TLS 1.2 client certificate and an SNI callback — six cells, five causes. The client
  gets the same alert in each; only the server's own error string names the cause: `no shared
  cipher`, `no suitable signature algorithm`, `peer did not return a certificate` or the callback
  failure.
- **The `SSLV3_` prefix names the alert's era, not the protocol.** OpenSSL reason mnemonics such as
  `SSLV3_ALERT_HANDSHAKE_FAILURE` keep an SSLv3 prefix although the alert is defined for TLS 1.2
  and TLS 1.3; OpenSSL 3.2 changed the printed text to `ssl/tls alert` and left the reason code
  alone.
- **Under TLS 1.3 the server's client-certificate alert arrives after `connect()` returned.** The
  missing-certificate and unknown-CA cells returned from the handshake in 5 of 5 runs and raised
  on the first read: alert 116 (`certificate_required`) and alert 48 (`unknown_ca`), each inside a
  19-byte encrypted application_data record (24 bytes on the wire). The same settings under TLS
  1.2 fail inside the handshake, the missing certificate as alert 40.
- **A hostname mismatch is the client's verdict.** The client raised `CERTIFICATE_VERIFY_FAILED`
  (verify code 62), sent alert 42 (`bad_certificate`) as a 7-byte plaintext record in both TLS
  versions under Python's default middlebox-compatibility option, and the server logged
  `SSLV3_ALERT_BAD_CERTIFICATE` and sent no alert. Clearing the option moved the client's alert to
  a 19-byte encrypted record in 5 of 5 runs.
- **Four look-alikes send no alert from the server.** An ALPN mismatch completed the handshake in
  5 of 5 runs with `selected_alpn_protocol()` returning `None`; a plain HTTP request to the TLS
  port got 0 bytes back and an EOF; a TLS ClientHello to a plain HTTP port got a 66-byte HTTP 400
  and `WRONG_VERSION_NUMBER`; in the hostname cases the client sent alert 42.
- **A version gap answers 70 and an SNI rejection 112, and the SNI alert stays plaintext even
  under TLS 1.3** because the callback runs while the ClientHello is parsed.

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    100 passed in 0.80s

The module and its tests use the Python standard library (`ssl`, `socket`, `threading`); the only
package in `requirements.txt` is pytest. The probes need Linux and the OpenSSL 3.x command line
client; `certs/` holds the test-only certificates (generated locally by `certs/generate.sh`, never
used in production): the test CA, the localhost server certificate, a client certificate signed
by that CA and a second CA with its own client certificate. The probes run in the article's order,
each writing its record under `results/`:

    for n in 01_host 02_matrix 03_cli 04_sources 05_middlebox 06_clienthello
    do
        python3 "probes/$n.py" || exit 1
    done

## Classify a handshake failure you already have

`tlsalert.classify()` returns a `Failure` — the reason code, alert number and name, cause class,
who sent the alert, the phase, and the ordered checks for that cause — when the caller supplies
`role` (`client` or `server`) and `phase` (`handshake` or `read`). `try_call()` runs a handshake
function and returns either the result or a `Failure`, re-raising anything that is not a TLS
failure (a cancelled asyncio task and a `KeyboardInterrupt` pass through untouched).
`is_handshake_failure()` answers only the alert-40 question. Its output on the recorded TLS 1.2
cipher-mismatch exception:

    $ python3 -c "import sys; sys.path.insert(0,'sandbox'); import tlsalert as ta; e=type('E',(Exception,),{'reason':'SSLV3_ALERT_HANDSHAKE_FAILURE'})('[SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] ssl/tls alert handshake failure (_ssl.c:1011)'); f=ta.classify(e); print(f.alert, f.alert_name, f.cause, f.side, f.phase, len(f.checks))"
    40 handshake_failure negotiation peer handshake 5

Six alert numbers the runs produced, and who sent each:

| Alert | Name | Where it was measured | Sent by |
|---|---|---|---|
| 40 | `handshake_failure` | TLS 1.2 cipher mismatch (Python and CLI); TLS 1.3 ciphersuite mismatch; TLS 1.3 signature-algorithm mismatch (CLI); TLS 1.2 client certificate missing; SNI callback returning 40 | server |
| 70 | `protocol_version` | both directions of a protocol version mismatch | server |
| 48 | `unknown_ca` | client certificate signed by a CA the server does not trust, TLS 1.2 and 1.3 | server |
| 112 | `unrecognized_name` | SNI callback returning unrecognized_name, TLS 1.2 and 1.3 | server |
| 116 | `certificate_required` | TLS 1.3 client certificate missing, delivered on the first read | server |
| 42 | `bad_certificate` | client rejected the server certificate (hostname mismatch), TLS 1.2 and 1.3 | client |

## What it measured

The five alert-40 causes in six cells (three Python and three CLI; the TLS 1.2 cipher mismatch runs
in both harnesses):

| Cause | TLS | Harness | Client reason / phrase | Server reason |
|---|---|---|---|---|
| TLS 1.2 cipher mismatch | 1.2 | Python | `SSLV3_ALERT_HANDSHAKE_FAILURE` | `NO_SHARED_CIPHER` |
| TLS 1.2 cipher mismatch | 1.2 | CLI | `ssl/tls alert handshake failure` | `no shared cipher` |
| TLS 1.3 ciphersuite mismatch | 1.3 | CLI | `ssl/tls alert handshake failure` | `no shared cipher` |
| TLS 1.3 signature-algorithm mismatch | 1.3 | CLI | `ssl/tls alert handshake failure` | `no suitable signature algorithm` |
| TLS 1.2 client certificate missing | 1.2 | Python | `SSLV3_ALERT_HANDSHAKE_FAILURE` | `PEER_DID_NOT_RETURN_A_CERTIFICATE` |
| SNI callback rejecting the name | 1.2 | Python | `SSLV3_ALERT_HANDSHAKE_FAILURE` | `CALLBACK_FAILED` |

The alert records the relay copied off the wire:

| Scenario | Direction | Bytes | Alert record, hex |
|---|---|---|---|
| TLS 1.2 cipher mismatch | server to client | 7 | `15030300020228` |
| TLS 1.2 version mismatch | server to client | 7 | `15030300020246` |
| TLS 1.2 client certificate missing | server to client | 2,042 | `15030300020228` |
| TLS 1.3 SNI name rejected | server to client | 7 | `15030300020270` |
| TLS 1.3 client certificate missing | server to client | 3,333; last record type 23, 19 bytes | none in clear; client reason `TLSV13_ALERT_CERTIFICATE_REQUIRED` |
| TLS 1.3 hostname mismatch, client rejects server | client to server | 1,536 | `1503030002022a` |

The first four rows are seven-byte records: type 21, legacy version `0303`, length 2, level 2.
The TLS 1.3 client-certificate cells moved the same 3,333 bytes server to client because the same
server flight went first — a 1,215-byte ServerHello, a 6-byte change_cipher_spec and encrypted
records of 28, 84, 1,616, 286 and 74 bytes — and both end with a 19-byte type 23 alert record;
only the alert description inside differs (48 unknown_ca against 116 certificate_required). The
middlebox-compatibility probe (`05_middlebox.json`, five runs per variant) shows the default
context's hostname alert as a plaintext 7-byte record in 5 of 5 runs and, with
`ssl.OP_ENABLE_MIDDLEBOX_COMPAT` cleared, as a 19-byte type 23 record in 5 of 5 (0 plaintext
alert records).

Where the client exception appeared (`02_matrix.json`, five runs per cell):

| Scenario | Handshake returned ok | Fails at | Alert number |
|---|---|---|---|
| TLS 1.3 client certificate missing | 5 of 5 | first read | 116 |
| TLS 1.3 client certificate untrusted | 5 of 5 | first read | 48 |
| TLS 1.2 client certificate missing | 0 of 5 | handshake | 40 |
| TLS 1.2 cipher mismatch | 0 of 5 | handshake | 40 |
| TLS 1.3 SNI name rejected | 0 of 5 | handshake | 112 |

The look-alike cells: an ALPN mismatch completed the handshake with `selected_alpn_protocol()`
returning `None` in 5 of 5 runs (the matching control selected `http/1.1` in 5 of 5); a plain HTTP
request to the TLS port made the server log `HTTP_REQUEST`, send 0 bytes and close, so the client
read an empty stream; a TLS ClientHello sent to a plain HTTP port drew a 66-byte
`HTTP/1.1 400 Bad Request` and client reason `WRONG_VERSION_NUMBER`.

ClientHello size (`06_clienthello.json`, five runs per variant): the Python default context sends a
1,478-byte record carrying the post-quantum hybrid `X25519MLKEM768` share (1,216 bytes) beside
`X25519` (32 bytes); `openssl s_client -groups X25519` sends 226 bytes, `-groups X25519MLKEM768`
1,402 bytes, and the OpenSSL CLI default 1,460 bytes. Medians of five loopback runs: TLS 1.2
cipher mismatch 0.84 ms (0.75 to 0.96) and TLS 1.3 client-certificate-missing 2.38 ms (2.25 to
2.52), descriptive only.

`results/04_sources.json` records 15 quoted sentences from five documents (RFC 8446, RFC 5246, the
Python `ssl` documentation, the OpenSSL `SSL_CTX_set_cipher_list` manual page and the nginx
`ngx_http_ssl_module` page), each found verbatim in the copy under `sources/`.

## What it cannot tell you

- One host, one stack: Linux 6.12.118-guest-1.2, glibc 2.41, CPython 3.12.16, OpenSSL 3.5.7
  (`ssl` module and CLI), 4 vCPUs, loopback TCP through a recording relay. Another OpenSSL build
  may word the alerts differently or deliver them at another moment.
- The TLS 1.3 ciphersuite and signature-algorithm cells ran only through the OpenSSL CLI. nginx,
  Apache, Java, Go and other stacks were not run; nginx is quoted from its documentation only and
  the alert it sends was not measured here.
- No expired or revoked certificate, no ALPN-rejecting server, no real network path, no MTU or
  middlebox beyond the local `OP_ENABLE_MIDDLEBOX_COMPAT` switch.
- Every timing is a loopback median of five runs and only descriptive; the byte totals are the
  record lengths the tap saw.
- The 15 quoted sentences were verified against the downloaded documents in `sources/`
  (`probes/04_sources.py`); they are documentation, not measurements.

The folder here is the article's download: six probes with the relay harness, the module, its
tests, the recorded JSON, the test certificates and the five documentation pages. The same files
as a zip: <https://techbobby.com/wp-content/uploads/2026/12/tls-alert-40-records-1.zip>.

Article: <https://techbobby.com/ssl-sslv3-alert-handshake-failure-alert-40-five-causes/>
