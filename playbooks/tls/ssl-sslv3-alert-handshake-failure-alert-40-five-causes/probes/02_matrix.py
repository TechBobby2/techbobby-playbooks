"""The scenario matrix: eighteen TLS attempts, five runs each, both ends recorded.

    python3 probes/02_matrix.py      # writes results/02_matrix.json
"""
from __future__ import annotations

import json
import pathlib
import socket
import statistics
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tlsharness as h  # noqa: E402
from ssl import TLSVersion as TV  # noqa: E402

OUT = h.RESULTS / "02_matrix.json"
RUNS = 5
PING = b"ping"

CELLS: dict[str, dict] = {
    "control_tls12": {
        "server": {"max_version": TV.TLSv1_2}, "client": {"max_version": TV.TLSv1_2}},
    "control_tls13": {"server": {}, "client": {}},
    "tls12_cipher_mismatch": {
        "server": {"max_version": TV.TLSv1_2, "ciphers": "ECDHE-RSA-AES128-GCM-SHA256"},
        "client": {"max_version": TV.TLSv1_2, "ciphers": "AES256-SHA"}},
    "tls12_server_min_13": {
        "server": {"min_version": TV.TLSv1_3}, "client": {"max_version": TV.TLSv1_2}},
    "tls12_client_min_13": {
        "server": {"max_version": TV.TLSv1_2}, "client": {"min_version": TV.TLSv1_3}},
    "tls12_client_cert_missing": {
        "server": {"max_version": TV.TLSv1_2, "verify": True},
        "client": {"max_version": TV.TLSv1_2}},
    "tls13_client_cert_missing": {"server": {"verify": True}, "client": {}},
    "tls12_client_cert_untrusted": {
        "server": {"max_version": TV.TLSv1_2, "verify": True},
        "client": {"max_version": TV.TLSv1_2, "cert_other_ca": True}},
    "tls13_client_cert_untrusted": {
        "server": {"verify": True}, "client": {"cert_other_ca": True}},
    "tls12_sni_unknown": {
        "server": {"max_version": TV.TLSv1_2, "sni_alert": 112},
        "client": {"max_version": TV.TLSv1_2}, "hostname": "nope.example"},
    "tls13_sni_unknown": {
        "server": {"sni_alert": 112}, "client": {}, "hostname": "nope.example"},
    "tls12_sni_handshake_failure": {
        "server": {"max_version": TV.TLSv1_2, "sni_alert": 40},
        "client": {"max_version": TV.TLSv1_2}, "hostname": "nope.example"},
    "alpn_mismatch": {"server": {"alpn": ["h2"]}, "client": {"alpn": ["http/1.1"]}},
    "alpn_match": {"server": {"alpn": ["h2", "http/1.1"]}, "client": {"alpn": ["http/1.1"]}},
    "tls12_hostname_mismatch": {
        "server": {"max_version": TV.TLSv1_2}, "client": {"max_version": TV.TLSv1_2},
        "hostname": "wrong.example"},
    "tls13_hostname_mismatch": {
        "server": {}, "client": {}, "hostname": "wrong.example"},
}

RAW_CELLS = ("plain_http_to_tls", "tls_to_plain_http")


def raw_plain_http_to_tls() -> dict:
    """A plain HTTP request on the TLS port: does the server send an alert?"""
    server = h.server_ctx()
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    server_port = listener.getsockname()[1]
    tap = h.Tap()
    tap.serve(server_port)
    result: dict = {}

    def server_side() -> None:
        try:
            conn, _ = listener.accept()
            conn.settimeout(5)
            with server.wrap_socket(conn, server_side=True) as tls:
                result["server_handshake"] = "ok"
                result["server_echo"] = tls.recv(64)
        except Exception as exc:                            # noqa: BLE001 - recorded
            result["server_exc"] = h.describe_exception(exc)
        finally:
            try:
                listener.close()
            except OSError:
                pass

    thread = threading.Thread(target=server_side, daemon=True)
    thread.start()
    started = time.perf_counter()
    client = socket.create_connection(("127.0.0.1", tap.port), timeout=5)
    client.settimeout(3)
    client.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
    try:
        data = client.recv(256)
        result["client_recv"] = data.decode("latin-1")
    except Exception as exc:                                # noqa: BLE001 - recorded
        result["client_exc"] = h.describe_exception(exc)
        result["client_exc"]["message"] = f"[Errno {exc.errno}] {exc.strerror}" \
            if isinstance(exc, OSError) and exc.errno else str(exc)
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
    client.close()
    thread.join(timeout=6)
    time.sleep(0.15)
    tap.close()
    to_server = bytes(tap.to_server)
    to_client = bytes(tap.to_client)
    result["tap"] = {
        "client_to_server": [],
        "server_to_client": h.parse_records(to_client),
        "client_to_server_bytes": len(to_server),
        "server_to_client_bytes": len(to_client),
        "server_to_client_tail_hex": to_client[-32:].hex(),
    }
    return result


def raw_tls_to_plain_http() -> dict:
    """A TLS ClientHello on a plain HTTP port: the client fails locally, no alert exists."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    plain_port = listener.getsockname()[1]
    tap = h.Tap()
    tap.serve(plain_port)
    result: dict = {}

    def server_side() -> None:
        conn, _ = listener.accept()
        conn.settimeout(5)
        try:
            result["plain_server_recv_first_bytes"] = conn.recv(256)[:8].hex()
        except OSError as exc:
            result["plain_server_recv_error"] = str(exc)
        conn.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        time.sleep(0.2)
        conn.close()
        listener.close()

    thread = threading.Thread(target=server_side, daemon=True)
    thread.start()
    started = time.perf_counter()
    ctx = h.client_ctx()
    try:
        raw = socket.create_connection(("127.0.0.1", tap.port), timeout=5)
        with ctx.wrap_socket(raw, server_hostname="localhost") as tls:
            result["client_handshake"] = "ok"
            result["client_version"] = tls.version()
    except Exception as exc:                                # noqa: BLE001 - recorded
        result["client_exc"] = h.describe_exception(exc)
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
    thread.join(timeout=6)
    time.sleep(0.15)
    tap.close()
    to_server = bytes(tap.to_server)
    to_client = bytes(tap.to_client)
    result["tap"] = {
        "client_to_server": h.parse_records(to_server),
        "server_to_client": h.parse_records(to_client),
        "client_to_server_bytes": len(to_server),
        "server_to_client_bytes": len(to_client),
        "server_to_client_tail_hex": to_client[-32:].hex(),
    }
    return result


def run_cell(name: str) -> list[dict]:
    spec = CELLS.get(name)
    runs = []
    for _ in range(RUNS):
        if name == "plain_http_to_tls":
            runs.append(raw_plain_http_to_tls())
        elif name == "tls_to_plain_http":
            runs.append(raw_tls_to_plain_http())
        else:
            server = h.server_ctx(**spec["server"])
            client = h.client_ctx(**spec["client"])
            runs.append(h.run_tls(server=server, client=client,
                                  server_hostname=spec.get("hostname", "localhost")))
    return runs


def stats(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 2), "min": round(min(values), 2),
            "max": round(max(values), 2)}


def outcome(run: dict, side: str) -> dict | None:
    return run.get(f"{side}_exc") or run.get(f"{side}_after")


def summarize(runs: list[dict]) -> dict:
    client_outcomes = [outcome(run, "client") for run in runs]
    server_outcomes = [outcome(run, "server") for run in runs]
    client_reasons = [row.get("reason") if row else "ok" for row in client_outcomes]
    server_reasons = [row.get("reason") if row else "ok" for row in server_outcomes]
    client_hs_ok = sum(1 for run in runs if run.get("client_handshake") == "ok")
    client_after = sum(1 for run in runs if run.get("client_after"))
    client_exc_at_hs = sum(1 for run in runs if run.get("client_exc"))
    server_after = sum(1 for run in runs if run.get("server_after"))
    server_exc_at_hs = sum(1 for run in runs if run.get("server_exc"))
    alerts = [run["tap"].get("alert") for run in runs]
    alert_present = [alert for alert in alerts if alert]
    client_alerts = [run["tap"].get("client_alert") for run in runs]
    client_alert_present = [alert for alert in client_alerts if alert]
    first_client = next((row for row in client_outcomes if row), None)
    first_server = next((row for row in server_outcomes if row), None)
    first_alert = alert_present[0] if alert_present else None
    first_client_alert = client_alert_present[0] if client_alert_present else None
    records = runs[0]["tap"]["server_to_client"]
    if not first_client and runs[0].get("client_handshake") != "ok":
        client_outcome = "eof"
    elif not first_client:
        client_outcome = "ok"
    elif runs[0].get("client_after"):
        client_outcome = "read_error"
    else:
        client_outcome = "handshake_error"
    summary = {
        "runs": len(runs),
        "client_outcome": client_outcome,
        "client_class": first_client["class"] if first_client else None,
        "client_reason": first_client["reason"] if first_client else None,
        "client_message": first_client["message"] if first_client else None,
        "client_reasons_all": client_reasons,
        "client_reason_consistent": len(set(client_reasons)) == 1,
        "client_handshake_ok_runs": client_hs_ok,
        "client_failed_at_handshake_runs": client_exc_at_hs,
        "client_failed_at_read_runs": client_after,
        "server_class": first_server["class"] if first_server else None,
        "server_reason": first_server["reason"] if first_server else None,
        "server_message": first_server["message"] if first_server else None,
        "server_reasons_all": server_reasons,
        "server_reason_consistent": len(set(server_reasons)) == 1,
        "server_handshake_ok_runs": sum(1 for run in runs if run.get("server_handshake") == "ok"),
        "server_failed_at_handshake_runs": server_exc_at_hs,
        "server_failed_after_runs": server_after,
        "alert": ({"number": first_alert["description"], "level": first_alert["level"],
                   "hex": first_alert["hex"], "record_len": first_alert["record_length"]}
                  if first_alert else None),
        "alert_consistent": len({json.dumps(alert, sort_keys=True) for alert in alerts}) == 1,
        "client_alert": ({"number": first_client_alert["description"],
                          "level": first_client_alert["level"],
                          "hex": first_client_alert["hex"],
                          "record_len": first_client_alert["record_length"]}
                         if first_client_alert else None),
        "client_alert_consistent": len({json.dumps(alert, sort_keys=True)
                                        for alert in client_alerts}) == 1,
        "encrypted_alert": bool(first_client and not first_alert
                                and any(record["type"] == 23 for record in records)),
        "server_to_client_record_types": [record["type_name"] for record in records][-4:],
        "server_to_client_record_count": len(records),
        "server_to_client_last_record": records[-1] if records else None,
        "server_bytes": stats([run["tap"]["server_to_client_bytes"] for run in runs]),
        "client_bytes": stats([run["tap"]["client_to_server_bytes"] for run in runs]),
        "elapsed_ms": stats([run["elapsed_ms"] for run in runs]),
        "version": runs[0].get("client_version") or runs[0].get("server_version"),
        "alpn_client": runs[0].get("client_alpn"),
        "alpn_server": runs[0].get("server_alpn"),
    }
    if runs[0].get("plain_server_recv_first_bytes"):
        summary["plain_server_recv_first_bytes"] = runs[0]["plain_server_recv_first_bytes"]
    if runs[0].get("client_recv") is not None:
        summary["client_recv"] = runs[0]["client_recv"]
    return summary


def main() -> None:
    record: dict = {"runs_per_cell": RUNS, "cells": {}, "runs": {}, "summary": {}}
    names = list(CELLS) + list(RAW_CELLS)
    for name in names:
        runs = run_cell(name)
        record["runs"][name] = runs
        record["summary"][name] = summarize(runs)
        row = record["summary"][name]
        print(f"{name:32s} client={row['client_outcome']:16s} reason={str(row['client_reason']):36s} "
              f"server={str(row['server_reason']):36s} alert={row['alert']['number'] if row['alert'] else None}")
    record["cells"] = len(names)
    record["attempts"] = len(names) * RUNS
    h.write_result("02_matrix.json", record)
    print(f"{record['cells']} cells, {record['attempts']} runs")


if __name__ == "__main__":
    main()
