# techbobby-playbooks

Reproducible Python playbooks for Linux errno, HTTP and TLS failures — measured, with tests.

Each directory is the code behind one write-up at [techbobby.com](https://techbobby.com): the
smallest reproduction, the recorded output, and the tests that keep the numbers from drifting.

## Playbooks

| Error / Symptom | Error strings | Finding | Playbook | Article |
|---|---|---|---|---|
| One connection, four nginx statuses | `nginx 499`, `408`, `400`, `502`, `504` | The status names the phase the connection died in: 499 for a complete request whose reader left, 408 for a timer between two reads, 400 for an unfinished head or body, and a 200 kept once a byte of the response has gone out | [nginx-499-vs-408](playbooks/http/nginx-499-vs-408-which-side-ended-the-connection/) | [techbobby.com](https://techbobby.com/nginx-499-vs-408-which-side-ended-the-connection/) |
| One body that stops early, four exception names | `IncompleteRead`, `ChunkedEncodingError`, `RemoteProtocolError`, `ClientPayloadError` | The class names the layer that noticed, not the event: a length cut, a reset, a stall and a broken chunk frame each move the name, and what the caller can still keep depends on whether it streamed the body | [incompleteread-vs-chunkedencodingerror](playbooks/http/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) | [techbobby.com](https://techbobby.com/incompleteread-vs-chunkedencodingerror-four-names-for-one-cut-body/) |
| A WebSocket that closes with 1006 | `1006`, `ConnectionClosedError`, `Abnormal Closure` | 1006 describes the frame that did not arrive: websockets reports it for 8 of 18 endings and aiohttp for 4, the two libraries read the same bytes as different codes in five endings, and websockets' own 1002, 1007 and 1011 never reach its caller | [websocket-close-code-1006](playbooks/http/websocket-close-code-1006-endings-not-a-close-frame/) | [techbobby.com](https://techbobby.com/websocket-close-code-1006-endings-not-a-close-frame/) |

## Running one

    cd playbooks/http/nginx-499-vs-408-which-side-ended-the-connection
    python3 -m pytest tests -q

Python 3.11 or newer on Linux, with pytest. The nginx playbook needs nothing beyond the standard
library; the truncation and websocket playbooks install their own `requirements.txt`, because they
drive requests, urllib3, httpx and aiohttp or websockets, aiohttp and h11. A playbook that opens
sockets binds loopback ports and is meant for a throwaway machine; its README says so.

## Layout

    playbooks/<category>/<slug>/
        README.md       how to run it, what it measured, what it cannot
        playbook.yaml   slug, category, article URL, date, test count
        sandbox/        the module under test
        probes/         the measurement scripts, one JSON per probe
        results/        the recorded output, where a test reads it
        tests/          pytest
        sources/        the quoted lines, with the script that fetches them

Categories: `http`, `linux`, `tls`, `python`, `automation`, `data`.

## Corrections

If a reproduction does not fail the way its notes say, open an issue with the kernel and Python
version you ran. A playbook that stopped reproducing is a bug in the playbook, and it gets fixed.

## License

MIT. See [LICENSE](LICENSE).
