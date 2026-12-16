# WebSocket close code 1006: the endings that are not a close frame

A loopback WebSocket origin that ends a connection in eighteen ways, three clients pointed at it
over 270 calls, and a wire reader that records what the origin actually wrote.

Article: <https://techbobby.com/websocket-close-code-1006-endings-not-a-close-frame/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    67 passed in 3.7s

The tests open loopback sockets and bind a port per run, so run them on a throwaway machine or in
a container. `tests/test_closecodes.py` reads `results/03_matrix.json`, `results/04_policy.json`
and `results/05_proxy.json`; `tests/test_sources.py` checks every RFC line against its section in
`sources/rfc6455.txt` and every library quotation against the installed file;
`tests/test_reserved_1006.py` reads the forbidden-code record.

The probes write `results/` themselves. `02_wire.py` takes a few seconds, `03_matrix.py` about two
minutes, the others less:

    python3 probes/02_wire.py
    python3 probes/03_matrix.py
    python3 probes/04_policy.py
    python3 probes/05_proxy.py
    python3 probes/06_sources.py
    python3 probes/07_maskreader.py
    python3 probes/08_reserved_1006.py

## The module, on its own

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox')
    import closecodes
    print(closecodes.classify({'code': 1006, 'sent_code': 1007,
                               'exc': ['ConnectionClosedError', 'UnicodeDecodeError'],
                               'message': 'sent 1007'}).kind)
    print(closecodes.classify({'code': 1006, 'sent_code': None,
                               'exc': ['ConnectionClosedError', 'EOFError'],
                               'message': ''}).kind)
    print(closecodes.describe(closecodes.classify({'code': 1006, 'sent_code': 1007,
                                                   'exc': [], 'message': ''})))"

    peer_frame_rejected
    no_close_frame
    kind=peer_frame_rejected code=1006 sent=1007 delivery=settled reconnect=no (the peer's close frame was refused)

`closecodes.classify()` reads the observation a client keeps (reported code, sent code, exception
chain, message) and returns a kind, whether a reconnect is worth attempting, and whether the last
message is settled. A 1006 that came from a lost transport is unknown delivery; only a refused
peer frame is permanent.

## What it measured

Eighteen endings, three clients (websockets async, websockets sync, aiohttp), five runs each, 54
cells stable. websockets reports 1006 in 8 of the 18 endings and aiohttp in 4. Four endings reach
1006 in both: a FIN with no close frame, a reset, a truncated frame, and a keepalive that expires.

The five endings where the two clients read the same bytes differently:

| Ending | websockets | aiohttp |
|---|---|---|
| close 1000 whose reason is not UTF-8 | 1006 (raises) | 1007 |
| a text frame that is not UTF-8, then close 1000 | 1000 | 1007 |
| close frame carrying 1005 | 1006 (raises) | 1002 |
| a close frame with a one-byte payload | 1006 (raises) | 1002 |
| a text frame masked by the server | 1006 (raises) | 1000 |

websockets writes a code of its own in five endings, and still hands its caller 1006 in all five:

| Ending | Code sent | Code reported |
|---|---|---|
| close 1000 whose reason is not UTF-8 | 1007 | 1006 |
| close frame carrying 1005 | 1002 | 1006 |
| close frame with a one-byte payload | 1002 | 1006 |
| a text frame masked by the server | 1002 | 1006 |
| keepalive expires (ping timeout) | 1011 | 1006 |

aiohttp's heartbeat sets 1006 without writing a close frame, and its readers accept a masked server
frame: both the C reader and the Python reader delivered the five bytes and reported 1000.

A TCP forwarder with a 0.6 s idle timer, written for the probe, cuts a quiet connection at 0.61 s
with 0 frames seen at the origin; every client reports 1006.

| Client | No keepalive | With keepalive |
|---|---|---|
| websockets | 1006 at 0.61 s, 0 frames at origin | 1000 at 3.62 s, 9 pings |
| websockets sync | 1006 at 0.61 s, 0 frames at origin | 1000 at 3.62 s, 9 pings |
| aiohttp | 1006 at 0.61 s, 0 frames at origin | 1000 at 3.00 s, 9 pings |

A close frame carrying 1006 is a protocol violation, so it has its own probe and record
(`results/08_reserved_1006.json`, 15 calls). websockets refuses it, sends 1002 and reports 1006
with `ConnectionClosedError`; aiohttp hands its caller 1006 as a code it read, with no exception,
after one message of five bytes, and closes with 1000. The difference comes from two allow-lists:
aiohttp's `WSCloseCode` has 13 codes including 1006, and websockets' `EXTERNAL_CLOSE_CODES` has 12
and none of 1005, 1006 or 1015.

In the library-policy record (`results/04_policy.json`), a 1,024-byte `max_size` with a 4,096-byte
message makes the server close with 1009, reported by every client, and the server handler was
recorded with 1006 in all 15 calls.

The raw wire record (`results/02_wire.json`) has the same 18 endings read five times each by a
reader that parses frames itself: FIN, reset, short frame, timeout, and the exact close frame the
origin wrote.

## Limits

- Loopback, plaintext `ws://`, one connection per call, no TLS, no extensions, no subprotocol.
  Browser clients, HTTP/2 stream resets, a real nginx or HAProxy, and compression are out of scope.
  The intermediary is a TCP forwarder written for the probe, not a configured proxy.
- Python 3.12.16 with websockets 17.4, aiohttp 3.14.5 and h11 0.16.0 only. Class names and
  messages from another minor version are not covered by these records.
- The code a client reports and the code it sent are separate fields on purpose. 1006 can never be
  sent, so a log line that keeps only the first cannot tell a lost transport from a frame the
  client refused itself.
- aiohttp's send path for a 1006 close frame was not measured, and nothing is claimed about it.
  The forbidden frame comes from the probe's own origin, because no conforming origin sends it.

## Records

`results/` holds the host record, the wire record, the client matrix, the library-policy record,
the proxy record, the quoted sources, the aiohttp reader record and the forbidden-code record. The
article's archive has the same JSON with the probes and tests:
<https://techbobby.com/wp-content/uploads/2026/12/websocket-1006-records.zip>.
