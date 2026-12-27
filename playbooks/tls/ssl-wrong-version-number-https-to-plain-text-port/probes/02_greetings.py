"""42 greeting cells x 5 fork-isolated runs: what a TLS client receives from a port that is not TLS.

    python3 probes/02_greetings.py    # writes results/02_greetings.json
"""
from __future__ import annotations

import json
import os

from common import save
from lab import Lab, attempt, describe, outcome_of, printable

NGINX_497 = (
    b"HTTP/1.1 400 Bad Request\r\nServer: nginx\r\nContent-Type: text/html\r\n"
    b"Connection: close\r\n\r\n<html><head><title>400 The plain HTTP request was sent to "
    b"HTTPS port</title></head><body><center><h1>400 Bad Request</h1></center><center>The "
    b"plain HTTP request was sent to HTTPS port</center><hr><center>nginx</center></body></html>"
)

CELLS: list[dict] = [
    # ---- plain-text greetings
    {"name": "http_400_nginx", "group": "greeting", "label": "nginx 497 page: HTTP/1.1 400",
     "payload": NGINX_497},
    {"name": "http_301_https", "group": "greeting", "label": "HTTP/1.1 301 to https://",
     "payload": b"HTTP/1.1 301 Moved Permanently\r\nLocation: https://example.com/\r\n"
                b"Content-Length: 0\r\nConnection: close\r\n\r\n"},
    {"name": "http_200_ok", "group": "greeting", "label": "HTTP/1.1 200 OK",
     "payload": b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok"},
    {"name": "ssh_banner", "group": "greeting", "label": "SSH-2.0 banner",
     "payload": b"SSH-2.0-OpenSSH_9.6p1 Debian-2\r\n"},
    {"name": "smtp_banner", "group": "greeting", "label": "SMTP 220 banner",
     "payload": b"220 mail.example.com ESMTP Postfix\r\n"},
    {"name": "ftp_banner", "group": "greeting", "label": "FTP 220 banner",
     "payload": b"220 (vsFTPd 3.0.3)\r\n"},
    {"name": "pop3_banner", "group": "greeting", "label": "POP3 +OK banner",
     "payload": b"+OK Dovecot ready.\r\n"},
    {"name": "imap_banner", "group": "greeting", "label": "IMAP untagged OK banner",
     "payload": b"* OK [CAPABILITY IMAP4rev1] Dovecot ready.\r\n"},
    {"name": "redis_error", "group": "greeting", "label": "Redis -ERR reply",
     "payload": b"-ERR unknown command 'GET'\r\n"},
    {"name": "redis_pong", "group": "greeting", "label": "Redis +PONG reply",
     "payload": b"+PONG\r\n"},
    {"name": "mysql_greeting", "group": "greeting", "label": "MySQL protocol 10 greeting",
     "payload": bytes([0x4A, 0, 0, 0, 0x0A]) + b"8.0.36\x00" + b"\x00" * 40},
    {"name": "memcached_error", "group": "greeting", "label": "memcached ERROR reply",
     "payload": b"ERROR\r\n"},
    # ---- framing: valid or invalid TLS record headers
    {"name": "record_handshake_0303", "group": "framing", "label": "handshake record, version 0303",
     "payload": b"\x16\x03\x03\x00\x05hello"},
    {"name": "record_handshake_0301", "group": "framing", "label": "handshake record, version 0301",
     "payload": b"\x16\x03\x01\x00\x05hello"},
    {"name": "record_handshake_0305", "group": "framing", "label": "handshake record, version 0305",
     "payload": b"\x16\x03\x05\x00\x05hello"},
    {"name": "record_appdata_0303", "group": "framing", "label": "application_data record, 0303",
     "payload": b"\x17\x03\x03\x00\x05hello"},
    {"name": "record_ccs_0303", "group": "framing", "label": "change_cipher_spec record, 0303",
     "payload": b"\x14\x03\x03\x00\x01\x01"},
    {"name": "record_ssl2_version", "group": "framing", "label": "handshake record, version 0200",
     "payload": b"\x16\x02\x00\x00\x05hello"},
    {"name": "record_zero_version", "group": "framing", "label": "handshake record, version 0000",
     "payload": b"\x16\x00\x00\x00\x05hello"},
    {"name": "ssl2_clienthello", "group": "framing", "label": "SSLv2 ClientHello header 80 2e",
     "payload": b"\x80\x2e\x01\x03\x01"},
    {"name": "zero_five", "group": "framing", "label": "five zero bytes",
     "payload": b"\x00\x00\x00\x00\x00"},
    {"name": "echo_clienthello", "group": "framing", "label": "the client's own ClientHello echoed",
     "payload": b"", "mode": "echo"},
    {"name": "alert_handshake_failure", "group": "framing", "label": "alert record, fatal 40",
     "payload": b"\x15\x03\x03\x00\x02\x02\x28"},
    {"name": "alert_protocol_version", "group": "framing", "label": "alert record, fatal 70",
     "payload": b"\x15\x03\x03\x00\x02\x02\x46"},
    {"name": "alert_bad_record_version", "group": "framing", "label": "alert record, version 0200",
     "payload": b"\x15\x02\x00\x00\x02\x02\x28"},
    {"name": "alert_v1_record", "group": "framing", "label": "alert record, version 0301",
     "payload": b"\x15\x03\x01\x00\x02\x02\x28"},
    # ---- HTTP request lines: the HTTP method prefixes OpenSSL recognises
    {"name": "request_get", "group": "request", "label": "GET / HTTP/1.1",
     "payload": b"GET / HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n"},
    {"name": "request_post", "group": "request", "label": "POST /login HTTP/1.1",
     "payload": b"POST /login HTTP/1.1\r\nHost: example.com\r\nContent-Length: 0\r\n\r\n"},
    {"name": "request_head", "group": "request", "label": "HEAD / HTTP/1.1",
     "payload": b"HEAD / HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_put", "group": "request", "label": "PUT /x HTTP/1.1",
     "payload": b"PUT /x HTTP/1.1\r\nHost: example.com\r\nContent-Length: 0\r\n\r\n"},
    {"name": "request_delete", "group": "request", "label": "DELETE /x HTTP/1.1",
     "payload": b"DELETE /x HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_options", "group": "request", "label": "OPTIONS * HTTP/1.1",
     "payload": b"OPTIONS * HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_patch", "group": "request", "label": "PATCH /x HTTP/1.1",
     "payload": b"PATCH /x HTTP/1.1\r\nHost: example.com\r\nContent-Length: 0\r\n\r\n"},
    {"name": "request_trace", "group": "request", "label": "TRACE / HTTP/1.1",
     "payload": b"TRACE / HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_connect", "group": "request", "label": "CONNECT example.com:443 HTTP/1.1",
     "payload": b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_lower_get", "group": "request", "label": "get / HTTP/1.1 (lowercase)",
     "payload": b"get / HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    {"name": "request_get_no_space", "group": "request", "label": "GET/ HTTP/1.1 (no space)",
     "payload": b"GET/ HTTP/1.1\r\nHost: example.com\r\n\r\n"},
    # ---- short reads, close and silence
    {"name": "close_after_hello", "group": "close", "label": "reads the ClientHello, closes",
     "payload": b"", "mode": "close"},
    {"name": "one_byte_then_close", "group": "close", "label": "one byte 'H', then close",
     "payload": b"H", "mode": "close"},
    {"name": "four_bytes_then_close", "group": "close", "label": "four bytes 'HTTP', then close",
     "payload": b"HTTP", "mode": "close"},
    {"name": "five_bytes_then_close", "group": "close", "label": "five bytes 'HTTP/', then close",
     "payload": b"HTTP/", "mode": "close"},
    {"name": "silent_250ms_timeout", "group": "close", "label": "accepts, sends nothing",
     "payload": b"", "mode": "hang", "hold_s": 0.6, "timeout": 0.25},
]

RUNS_EACH = 5
CHILD_TIMEOUT = 0.25


def run_cell(cell: dict) -> dict:
    lab = Lab(cell["payload"], mode=cell.get("mode", "send"), read_first=True,
              hold_s=cell.get("hold_s", 0.0))
    lab.__enter__()
    try:
        record = attempt(lab.port, timeout=cell.get("timeout", CHILD_TIMEOUT))
    finally:
        lab.join()
    record["client_hello_bytes"] = len(lab.received)
    record["received_first5_hex"] = " ".join(f"{b:02x}" for b in lab.received[:5])
    return record


def fork_cell(cell: dict) -> dict:
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_fd)
        try:
            payload = run_cell(cell)
        except BaseException as exc:                            # noqa: BLE001 - recorded
            payload = {"ok": False, **describe(exc)}
        os.write(write_fd, json.dumps(payload).encode())
        os.close(write_fd)
        os._exit(0)
    os.close(write_fd)
    chunks = []
    while True:
        chunk = os.read(read_fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    os.close(read_fd)
    os.waitpid(pid, 0)
    data = b"".join(chunks).decode()
    return json.loads(data) if data else {"ok": False, "class": "EmptyChild"}


def main() -> None:
    cells: dict[str, dict] = {}
    groups: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    all_identical = True
    for cell in CELLS:
        runs = [fork_cell(cell) for _ in range(RUNS_EACH)]
        first = runs[0]
        keys = ("ok", "class", "reason", "library", "errno", "message", "code_line")
        identical = sum(1 for run in runs
                        if all(run.get(key) == first.get(key) for key in keys))
        outcome = outcome_of(first)
        payload = cell["payload"]
        first5 = payload[:5] if payload is not None and cell.get("mode") != "echo" else b""
        if cell.get("mode") == "echo":
            first5 = bytes.fromhex(first["received_first5_hex"]) if first.get("received_first5_hex") else b""
        record = {
            "label": cell["label"], "group": cell["group"], "mode": cell.get("mode", "send"),
            "runs": RUNS_EACH, "identical_runs": identical,
            "runner": "forked child" if True else "",
            "bytes_sent": len(payload) if payload is not None else 0,
            "first5_hex": " ".join(f"{b:02x}" for b in first5) if first5 else "",
            "first5_ascii": printable(first5) if first5 else "",
            "client_hello_bytes": first.get("client_hello_bytes"),
        }
        for key in ("ok", "class", "reason", "library", "errno", "errno_name", "message",
                    "code_line", "reason_from_message", "elapsed_us"):
            record[key] = first.get(key)
        record["outcome"] = outcome
        cells[cell["name"]] = record
        groups[cell["group"]] = groups.get(cell["group"], 0) + 1
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        if identical != RUNS_EACH:
            all_identical = False
        print(f"{cell['name']:28s} {outcome:32s} {identical}/{RUNS_EACH}  first5={record['first5_ascii']!r}")
    meta = {
        "cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
        "groups": groups, "outcomes": outcomes, "all_identical": all_identical,
        "timeout_s": CHILD_TIMEOUT,
    }
    save("02_greetings.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
