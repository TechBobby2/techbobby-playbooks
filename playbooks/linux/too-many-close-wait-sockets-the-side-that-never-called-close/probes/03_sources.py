"""Verify every quotation (documentation and installed CPython source) against its saved text.

    python3 probes/03_sources.py     # writes results/03_sources.json

The documentation pages were fetched once (sources/downloads.json keeps the URL and sha256 of
both the download and the extracted text). The CPython source is a verbatim copy of the three
installed stdlib files (sources/clients/manifest.json keeps version, line count and sha256).
This probe checks that each quoted passage is still on the saved lines it names.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "03_sources.json"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


QUOTES = [
    {"key": "rfc_cw_def", "file": "rfc9293.txt", "start": 753, "end": 754,
     "page": "RFC 9293, section 3.3.2, CLOSE-WAIT"},
    {"key": "rfc_fin_ack", "file": "rfc9293.txt", "start": 3888, "end": 3892,
     "page": "RFC 9293, section 3.10.7.4, FIN bit"},
    {"key": "rfc_send_cw", "file": "rfc9293.txt", "start": 3046, "end": 3049,
     "page": "RFC 9293, section 3.10.2 SEND Call, CLOSE-WAIT STATE"},
    {"key": "rfc_close_cw", "file": "rfc9293.txt", "start": 3164, "end": 3167,
     "page": "RFC 9293, section 3.10.4 CLOSE Call, CLOSE-WAIT STATE"},
    {"key": "rfc_timewait_def", "file": "rfc9293.txt", "start": 765, "end": 768,
     "page": "RFC 9293, section 3.3.2, TIME-WAIT"},
    {"key": "sock_recv_empty", "file": "python-socket.txt", "start": 1160, "end": 1164,
     "page": "Python documentation, socket.recv"},
    {"key": "sock_shutdown", "file": "python-socket.txt", "start": 1405, "end": 1409,
     "page": "Python documentation, socket.shutdown"},
    {"key": "asyncio_eof_return", "file": "python-asyncio-protocol.txt", "start": 393,
     "end": 401, "page": "Python documentation, asyncio.Protocol.eof_received"},
    {"key": "asyncio_eof_ssl", "file": "python-asyncio-protocol.txt", "start": 402,
     "end": 404, "page": "Python documentation, asyncio.Protocol.eof_received"},
    {"key": "http_protocol_version", "file": "python-http-server.txt", "start": 159,
     "end": 166, "page": "Python documentation, http.server, protocol_version"},
    {"key": "http_close_connection", "file": "python-http-server.txt", "start": 110,
     "end": 113, "page": "Python documentation, http.server, close_connection"},
    {"key": "sysctl_fin_timeout", "file": "ip-sysctl.txt", "start": 320, "end": 328,
     "page": "Linux kernel documentation, ip-sysctl, tcp_fin_timeout"},
    {"key": "sysctl_max_orphans", "file": "ip-sysctl.txt", "start": 398, "end": 408,
     "page": "Linux kernel documentation, ip-sysctl, tcp_max_orphans"},
    {"key": "sysctl_tw_reuse", "file": "ip-sysctl.txt", "start": 739, "end": 747,
     "page": "Linux kernel documentation, ip-sysctl, tcp_tw_reuse"},
    {"key": "tcp7_linger2", "file": "tcp7.txt", "start": 649, "end": 655,
     "page": "tcp(7) manual, TCP_LINGER2"},
]

SOURCE_QUOTES = [
    {"key": "src_http_readline", "file": "clients/cpython-3.12.16/http_server.py",
     "start": 408, "end": 417,
     "page": "CPython 3.12.16, http/server.py, handle_one_request"},
    {"key": "src_http_handle", "file": "clients/cpython-3.12.16/http_server.py",
     "start": 436, "end": 442, "page": "CPython 3.12.16, http/server.py, handle"},
    {"key": "src_socketserver_finally", "file": "clients/cpython-3.12.16/socketserver.py",
     "start": 696, "end": 701,
     "page": "CPython 3.12.16, socketserver.py, process_request_thread"},
    {"key": "src_socketserver_shutdown_wr", "file": "clients/cpython-3.12.16/socketserver.py",
     "start": 513, "end": 525,
     "page": "CPython 3.12.16, socketserver.py, shutdown_request"},
    {"key": "src_asyncio_read_eof",
     "file": "clients/cpython-3.12.16/asyncio_selector_events.py", "start": 1022, "end": 1024,
     "page": "CPython 3.12.16, asyncio/selector_events.py, _read_ready__data_received"},
    {"key": "src_asyncio_on_eof",
     "file": "clients/cpython-3.12.16/asyncio_selector_events.py", "start": 1034, "end": 1053,
     "page": "CPython 3.12.16, asyncio/selector_events.py, _read_ready__on_eof"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and len(quote) > 10
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def check_manifest() -> list[str]:
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["files"]:
        path = SOURCES / "clients" / entry["relative"]
        if not path.exists():
            problems.append(f"missing source copy {entry['relative']}")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            problems.append(f"{entry['relative']} sha256 changed: {digest} != {entry['sha256']}")
    return problems


def main() -> None:
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    missing += missing_source + check_manifest()
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes,
               "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)}); "
          f"missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:30} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file']}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:70]}")


if __name__ == "__main__":
    main()
