"""Where the TLS 1.3 certificate_required alert lands: source lines, -v sequence, timing.

Three things are recorded here, all from files kept beside the records archive:

1. the quoted lines from upstream curl 8.14.1, OpenSSL 3.5.10 and RFC 8446, located in the
   downloaded files (file sha256, line start and end, the text itself);
2. the frame sequence curl -v prints against the TLS 1.3 certificate-requiring server and
   against the same server capped at TLS 1.2, with exit codes over repeated runs;
3. the write-out fields `%{exitcode}|%{time_appconnect}|%{time_total}|%{http_code}` on the
   same two servers, to show whether the TLS handshake completed before the failure.

    python3 probes/04_tls13_alert.py

Writes results/04_tls13_alert.json and sources/quotes_tls13.txt.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import curlcase as cc  # noqa: E402

VERBOSE_RUNS_13 = 20
VERBOSE_RUNS_12 = 5
WRITEOUT_RUNS = 7

QUOTES: list[tuple[str, str, str]] = [
    # curl 8.14.1
    ("curl_connect_call", "curl-8.14.1/lib/vtls/openssl.c", "err = SSL_connect(octx->ssl);"),
    ("curl_connect_tlsv13_reason", "curl-8.14.1/lib/vtls/openssl.c",
     "(reason == SSL_R_TLSV13_ALERT_CERTIFICATE_REQUIRED)) {"),
    ("curl_connect_clientcert", "curl-8.14.1/lib/vtls/openssl.c",
     "result = CURLE_SSL_CLIENTCERT;"),
    ("curl_connect_error", "curl-8.14.1/lib/vtls/openssl.c",
     'failf(data, "TLS connect error: %s",'),
    ("curl_connected_fine", "curl-8.14.1/lib/vtls/openssl.c",
     "/* we connected fine, we are not waiting for anything else. */"),
    ("curl_connection_using", "curl-8.14.1/lib/vtls/openssl.c",
     'infof(data, "SSL connection using %s / %s / %s / %s",'),
    ("curl_certinfo", "curl-8.14.1/lib/vtls/openssl.c",
     "(void)ossl_certchain(data, octx->ssl);"),
    ("curl_recv_fail", "curl-8.14.1/lib/vtls/openssl.c",
     'failf(data, OSSL_PACKAGE " SSL_read: %s, errno %d",'),
    ("curl_send_fail", "curl-8.14.1/lib/vtls/openssl.c",
     'failf(data, OSSL_PACKAGE " SSL_write: %s, errno %d",'),
    ("curl_alert_msg_type", "curl-8.14.1/lib/vtls/openssl.c",
     "msg_type = (((const char *)buf)[0] << 8) + ((const char *)buf)[1];"),
    ("curl_alert_desc_long", "curl-8.14.1/lib/vtls/openssl.c",
     "msg_name = SSL_alert_desc_string_long(msg_type);"),
    ("curl_exit_35", "curl-8.14.1/include/curl/curl.h",
     "CURLE_SSL_CONNECT_ERROR,       /* 35 - wrong when connecting with SSL */"),
    ("curl_exit_55", "curl-8.14.1/include/curl/curl.h",
     "CURLE_SEND_ERROR,              /* 55 - failed sending network data */"),
    ("curl_exit_56", "curl-8.14.1/include/curl/curl.h",
     "CURLE_RECV_ERROR,              /* 56 - failure in receiving network data */"),
    ("curl_exit_98", "curl-8.14.1/include/curl/curl.h",
     "CURLE_SSL_CLIENTCERT,          /* 98 - client-side certificate required */"),
    ("curl_tool_writeout_certinfo", "curl-8.14.1/src/config2setopts.c",
     "my_setopt_long(curl, CURLOPT_CERTINFO, 1);"),
    # OpenSSL 3.5.10
    ("ossl_alert_value", "openssl-3.5.10/include/openssl/tls1.h",
     "#define TLS13_AD_CERTIFICATE_REQUIRED 116 /* fatal */"),
    ("ossl_reason_offset", "openssl-3.5.10/include/openssl/ssl.h.in",
     "#define SSL_AD_REASON_OFFSET 1000"),
    ("ossl_ad_certificate_required", "openssl-3.5.10/include/openssl/ssl.h.in",
     "#define SSL_AD_CERTIFICATE_REQUIRED TLS13_AD_CERTIFICATE_REQUIRED"),
    ("ossl_reason_code", "openssl-3.5.10/include/openssl/sslerr.h",
     "#define SSL_R_TLSV13_ALERT_CERTIFICATE_REQUIRED 1116"),
    ("ossl_reason_string", "openssl-3.5.10/crypto/ssl_err.c",
     '"tlsv13 alert certificate required" },'),
    ("ossl_srvr_fatal", "openssl-3.5.10/ssl/statem/statem_srvr.c",
     "SSLfatal(s, SSL_AD_CERTIFICATE_REQUIRED,\n"
     "                SSL_R_PEER_DID_NOT_RETURN_A_CERTIFICATE);"),
    ("ossl_clnt_ok", "openssl-3.5.10/ssl/statem/statem_clnt.c",
     "case TLS_ST_CW_FINISHED:\n        st->hand_state = TLS_ST_OK;"),
    ("ossl_recv_alert_reason", "openssl-3.5.10/ssl/record/rec_layer_s3.c",
     "SSLfatal_data(s, SSL_AD_NO_ALERT,\n"
     "                SSL_AD_REASON_OFFSET + alert_descr,"),
    ("ossl_alert_desc_unknown", "openssl-3.5.10/ssl/ssl_stat.c",
     'case TLS1_AD_NO_APPLICATION_PROTOCOL:\n'
     '        return "no application protocol";\n'
     "    default:\n"
     '        return "unknown";'),
    # RFC 8446
    ("rfc_client_responds", "rfc8446.txt",
     "Upon receiving the server's messages, the client responds with its"),
    ("rfc_handshake_complete", "rfc8446.txt",
     "At this point, the handshake is complete, and the client and server"),
    ("rfc_empty_cert", "rfc8446.txt",
     "suitable certificate is available, the client MUST send a Certificate"),
    ("rfc_server_may_abort", "rfc8446.txt",
     'handshake with a "certificate_required" alert.  Also, if some aspect'),
    ("rfc_alert_definition", "rfc8446.txt",
     "certificate_required:  Sent by servers when a client certificate is"),
]


def line_of(text: str, index: int) -> int:
    """Line number counted on newline characters only (the RFC has form feeds inside)."""
    return text.count("\n", 0, index) + 1


def verify_quotes() -> dict:
    files: dict[str, dict] = {}
    quotes = []
    missing = []
    for key, rel, needle in QUOTES:
        path = SOURCES / rel
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        if rel not in files:
            files[rel] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                          "lines": text.count("\n") + 1}
        at = text.find(needle)
        record = {"key": key, "file": rel, "found": at != -1}
        if at != -1:
            record["line_start"] = line_of(text, at)
            record["line_end"] = line_of(text, at + len(needle) - 1)
            record["text"] = needle
        else:
            missing.append(key)
        quotes.append(record)
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    for name, record in downloads.items():
        if name in ("curl-8.14.1.tar.gz", "openssl-3.5.10.tar.gz"):
            stem = name.rsplit(".tar.gz", 1)[0]
            api = json.loads((SOURCES / f"gh_release_{stem}.json").read_text(encoding="utf-8"))
            asset = [a for a in api["assets"] if a["name"] == name][0]
            record["github_asset_digest_matches"] = (
                asset["digest"] == "sha256:" + record["sha256"])
    return {"downloads": downloads, "files": files, "quotes": quotes,
            "total": len(quotes), "verified": len(quotes) - len(missing), "missing": missing}


HANDSHAKE = re.compile(
    r"^\* (TLSv1\.[23]) \((IN|OUT)\), (TLS handshake|TLS change cipher|TLS alert), "
    r"(.+?) \((\d+)\):")
SSL_LINE = re.compile(r"^\* SSL connection using (.+)$")
ALERT_LINE = re.compile(r"^\* TLSv1\.[23] \((IN|OUT)\), TLS alert, (.+) \((\d+)\):")


def parse_trace(stderr: str, port: int) -> dict:
    """The ordered events of a curl -v run, with the port and the failure line named."""
    lines = stderr.splitlines()
    events = []
    failure_index = None
    handshake_index = None
    alert = None
    for index, line in enumerate(lines):
        if line.startswith("*   Trying "):
            events.append({"kind": "trying line",
                           "text": f"Trying 127.0.0.1:{port}...".replace(str(port), "{port}")})
            continue
        m = HANDSHAKE.match(line)
        if m:
            version, direction, kind, name, number = m.groups()
            events.append({"kind": kind, "version": version, "direction": direction,
                           "name": name, "number": int(number)})
            if kind == "TLS alert" and alert is None:
                code = int(number)
                alert = {"verbose_number": code, "level": code >> 8,
                         "description": code & 0xFF, "direction": direction,
                         "name": name.strip()}
            continue
        if SSL_LINE.match(line):
            events.append({"kind": "handshake complete line", "text": line[2:]})
            handshake_index = index
            continue
        if line.startswith("* Connected to "):
            events.append({"kind": "connected line", "text": line[2:].replace(str(port), "{port}")})
            continue
        if line.startswith("* using HTTP/"):
            events.append({"kind": "protocol line", "text": line[2:]})
            continue
        if line.startswith("> GET "):
            events.append({"kind": "request line", "text": line})
            continue
        if line.startswith("* OpenSSL SSL_read:") or line.startswith("* OpenSSL SSL_write:"):
            events.append({"kind": "failure line", "text": line[2:]})
            if failure_index is None:
                failure_index = index
            continue
        if line.startswith("curl: ("):
            events.append({"kind": "final stderr line", "text": line})
            continue
    return {
        "events": events,
        "handshake_complete_line": handshake_index is not None,
        "handshake_complete_before_failure":
            handshake_index is not None and failure_index is not None
            and handshake_index < failure_index,
        "request_before_failure": any(e["kind"] == "request line" for e in events)
        and failure_index is not None,
        "alert": alert,
        "final_line": next((e["text"] for e in reversed(events)
                            if e["kind"] == "final stderr line"), ""),
    }


def run_verbose(tls_kind: str, extra_args: list[str], runs: int) -> dict:
    exits: dict[str, int] = {}
    traces: dict[str, dict] = {}
    ssl_lines: set[str] = set()
    alerts: list[dict] = []
    first_failures: dict[str, str] = {}
    for _ in range(runs):
        ctx = cc.tls_context(tls_kind)
        server = cc.Server(cc.behavior("tls_ok", {}), tls_ctx=ctx)
        server.start()
        try:
            port = server.port
            done = subprocess.run(
                ["curl", "-sS", "-o", "/dev/null", "-v", "-k"] + extra_args
                + [f"https://127.0.0.1:{port}/"],
                capture_output=True, text=True, timeout=20)
            time.sleep(0.05)
            stderr = done.stderr
            key = str(done.returncode)
            exits[key] = exits.get(key, 0) + 1
            for line in stderr.splitlines():
                m = SSL_LINE.match(line)
                if m:
                    ssl_lines.add(line[2:])
            parsed = parse_trace(stderr, port)
            parsed["exit"] = done.returncode
            parsed["stderr_first"] = stderr.strip().splitlines()[-1] if stderr.strip() else ""
            if parsed["alert"] is not None:
                alerts.append(parsed["alert"])
            if key not in traces:
                traces[key] = parsed
                first_failures[key] = next(
                    (e["text"] for e in parsed["events"] if e["kind"] == "failure line"), "")
        finally:
            server.close()
    return {"runs": runs, "exits": exits, "exit_counts": {k: v for k, v in exits.items()},
            "ssl_connection_line": sorted(ssl_lines), "alerts": alerts, "traces": traces}


def trimmed_block(trace: dict, port_placeholder: str = "{port}") -> str:
    lines = []
    for event in trace["events"]:
        kind = event["kind"]
        if kind in ("TLS handshake", "TLS change cipher", "TLS alert"):
            direction = event["direction"]
            lines.append(f"* {event['version']} ({direction}), {kind}, "
                         f"{event['name']} ({event['number']}):")
        elif kind in ("trying line", "handshake complete line", "connected line",
                      "protocol line", "failure line"):
            lines.append("* " + event["text"])
        elif kind == "request line":
            lines.append(event["text"])
        elif kind == "final stderr line":
            lines.append(event["text"])
    return "\n".join(lines)


def run_writeout(tls_kind: str, extra_args: list[str], runs: int) -> dict:
    fmt = "%{exitcode}|%{time_appconnect}|%{time_total}|%{http_code}"
    samples = []
    for _ in range(runs):
        ctx = cc.tls_context(tls_kind)
        server = cc.Server(cc.behavior("tls_ok", {}), tls_ctx=ctx)
        server.start()
        try:
            port = server.port
            done = subprocess.run(
                ["curl", "-sS", "-o", "/dev/null", "-w", fmt, "-k"] + extra_args
                + [f"https://127.0.0.1:{port}/"],
                capture_output=True, text=True, timeout=20)
            time.sleep(0.05)
            fields = done.stdout.strip().split("|")
            exit_code, appconnect, total, http_code = (
                int(fields[0]), float(fields[1]), float(fields[2]), fields[3])
            samples.append({"exit": done.returncode, "exit_field": exit_code,
                            "appconnect_ms": round(appconnect * 1000, 1),
                            "total_ms": round(total * 1000, 1), "http_code": http_code,
                            "stderr_first": done.stderr.strip().splitlines()[0]
                            if done.stderr.strip() else "",
                            "port_matches_exit": exit_code == done.returncode})
        finally:
            server.close()
    exits: dict[str, int] = {}
    for sample in samples:
        exits[str(sample["exit"])] = exits.get(str(sample["exit"]), 0) + 1
    appconnect = sorted(sample["appconnect_ms"] for sample in samples)
    totals = sorted(sample["total_ms"] for sample in samples)
    return {"runs": runs, "format": fmt, "exits": exits, "samples": samples,
            "appconnect_ms": {"min": appconnect[0], "median": appconnect[len(appconnect) // 2],
                              "max": appconnect[-1]},
            "total_ms": {"min": totals[0], "median": totals[len(totals) // 2],
                         "max": totals[-1]}}


def run_retry_all(runs: int = 3) -> dict:
    """The TLS 1.3 certificate cell with --retry 1 --retry-all-errors (two servers per run)."""
    spec = {"name": "tls13_retry_all", "group": "retry", "kind": "sequence",
            "tls": "require_client", "first": "tls_ok",
            "args": ["-k", "--retry", "1", "--retry-all-errors"]}
    cell = cc.run_cell(spec, runs)
    summary = cell["summary"]
    return {"runs": runs, "exit": summary["exit"], "exits": summary["exits"],
            "conns": summary["conns"], "stderr_lines": summary["stderr_lines"],
            "duration_ms": summary["duration_ms"],
            "conn_gaps_ms": summary.get("conn_gaps_ms"),
            "message": summary["message"],
            "stderr_text": cell["runs"][0]["stderr_text"]}


def main() -> None:
    cc.ensure_cert()
    sources = verify_quotes()
    if sources["missing"]:
        raise SystemExit(f"source quotes not found: {sources['missing']}")

    tls13 = run_verbose("require_client", [], VERBOSE_RUNS_13)
    tls12 = run_verbose("require_client_tls12", ["--tls-max", "1.2"], VERBOSE_RUNS_12)
    tls13_writeout = run_writeout("require_client", [], WRITEOUT_RUNS)
    tls12_writeout = run_writeout("require_client_tls12", ["--tls-max", "1.2"], WRITEOUT_RUNS)
    tls13_retry = run_retry_all()

    if tls13_writeout["appconnect_ms"]["median"] <= 0:
        raise SystemExit("TLS 1.3 write-out reported no completed handshake")
    if tls12_writeout["appconnect_ms"]["max"] != 0:
        raise SystemExit("TLS 1.2 write-out reported a completed handshake")
    if "56" not in tls13["traces"]:
        raise SystemExit("no exit 56 verbose trace for the TLS 1.3 cell was captured")
    if tls13["traces"]["56"]["alert"] is None or tls13["traces"]["56"]["alert"]["description"] != 116:
        raise SystemExit("the TLS 1.3 alert line did not decode to description 116")
    if not tls13["traces"]["56"]["handshake_complete_before_failure"]:
        raise SystemExit("the exit 56 trace does not show the handshake completed first")
    if tls12["traces"].get("35", {}).get("handshake_complete_line"):
        raise SystemExit("the TLS 1.2 trace unexpectedly completed a handshake")
    if "55" not in tls13["traces"]:
        print("note: no exit 55 verbose trace was captured in this run")

    numbered = {q["key"]: q["text"] for q in sources["quotes"]}

    def number(key: str, pattern: str) -> int:
        match = re.search(pattern, numbered[key])
        if not match:
            raise SystemExit(f"no number matching {pattern!r} in quote {key}")
        return int(match.group(1))

    numbers = {
        "curl_exit_connect": number("curl_exit_35", r"/\* (\d+) -"),
        "curl_exit_send": number("curl_exit_55", r"/\* (\d+) -"),
        "curl_exit_recv": number("curl_exit_56", r"/\* (\d+) -"),
        "curl_exit_clientcert": number("curl_exit_98", r"/\* (\d+) -"),
        "alert_certificate_required": number("ossl_alert_value", r"REQUIRED (\d+)"),
        "reason_offset": number("ossl_reason_offset", r"OFFSET (\d+)"),
        "reason_code": number("ossl_reason_code", r"REQUIRED (\d+)"),
    }
    if numbers["reason_offset"] + numbers["alert_certificate_required"] != numbers["reason_code"]:
        raise SystemExit("the alert description and reason offset do not add up to the reason")
    if not all(record.get("github_asset_digest_matches")
               for name, record in sources["downloads"].items()
               if name.endswith(".tar.gz")):
        raise SystemExit("a downloaded tarball's sha256 does not match the GitHub asset digest")

    trace_56 = tls13["traces"]["56"]
    trace_block = trimmed_block(trace_56)
    record = {
        "sources": sources,
        "numbers": numbers,
        "direct": {
            "tls13_verbose": tls13,
            "tls12_verbose": tls12,
            "tls13_writeout": tls13_writeout,
            "tls12_writeout": tls12_writeout,
            "tls13_retry_all": tls13_retry,
            "alert_codes": {
                "tls13": trace_56["alert"],
                "tls12": tls12["traces"].get("35", {}).get("alert"),
            },
        },
        "trace_block": trace_block,
        "abstracts": {
            "tls13_verbose_runs": tls13["runs"],
            "tls13_verbose_56": tls13["exits"].get("56", 0),
            "tls13_verbose_55": tls13["exits"].get("55", 0),
            "tls12_verbose_runs": tls12["runs"],
            "tls12_verbose_35": tls12["exits"].get("35", 0),
            "tls13_writeout_runs": tls13_writeout["runs"],
            "tls13_writeout_exits": tls13_writeout["exits"],
            "tls12_writeout_runs": tls12_writeout["runs"],
            "tls12_writeout_35": tls12_writeout["exits"].get("35", 0),
            "tls13_retry_runs": tls13_retry["runs"],
            "tls13_retry_conns": tls13_retry["conns"]["median"],
            "tls13_retry_lines": tls13_retry["stderr_lines"],
            "tls13_retry_med": tls13_retry["duration_ms"]["median"],
        },
    }
    (RESULTS / "04_tls13_alert.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    lines = ["Quoted source lines (verified against the downloaded files)", "=" * 62, ""]
    for record_q in sources["quotes"]:
        where = f"{record_q['file']}:{record_q['line_start']}"
        if record_q["line_end"] != record_q["line_start"]:
            where += f"-{record_q['line_end']}"
        lines.append(f"[{record_q['key']}] {where}")
        lines.append(record_q["text"])
        lines.append("")
    (SOURCES / "quotes_tls13.txt").write_text("\n".join(lines), encoding="utf-8")

    print(f"sources: {sources['verified']}/{sources['total']} quoted lines found in "
          f"{len(sources['files'])} files")
    print(f"TLS 1.3 verbose: exits {tls13['exits']}; handshake line: "
          f"{tls13['ssl_connection_line']}")
    print(f"TLS 1.3 alert: {trace_56['alert']}")
    print(f"TLS 1.2 verbose: exits {tls12['exits']}; handshake line: "
          f"{tls12['ssl_connection_line']}; alert: "
          f"{tls12['traces'].get('35', {}).get('alert')}")
    print(f"TLS 1.3 write-out: exits {tls13_writeout['exits']} appconnect "
          f"{tls13_writeout['appconnect_ms']}")
    print(f"TLS 1.2 write-out: exits {tls12_writeout['exits']} appconnect "
          f"{tls12_writeout['appconnect_ms']}")
    print(f"TLS 1.3 with --retry 1 --retry-all-errors: exits {tls13_retry['exits']} "
          f"conns {tls13_retry['conns']} lines {tls13_retry['stderr_lines']} "
          f"median {tls13_retry['duration_ms']['median']} ms")
    print("trace block:\n" + trace_block)


if __name__ == "__main__":
    main()
