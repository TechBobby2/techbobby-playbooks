"""The TLS 1.3 cases Python's ssl module cannot configure, driven with the OpenSSL CLI.

Python 3.12 exposes TLS 1.2 cipher lists but not TLS 1.3 ciphersuites or signature
algorithms. openssl s_server and s_client can set both, so the ciphersuite and
signature-algorithm mismatches are measured here, five runs per cell, with the
alert number and the alert line printed by -msg.

    python3 probes/03_cli.py        # writes results/03_cli.json
"""
from __future__ import annotations

import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tlsharness as h  # noqa: E402

OUT = h.RESULTS / "03_cli.json"
RUNS = 5
CERT = str(h.CERTS / "server.pem")
KEY = str(h.CERTS / "server.key")
CA = str(h.CERTS / "ca.pem")

CELLS: dict[str, dict] = {
    "tls13_suite_mismatch": {
        "server": ["-tls1_3", "-ciphersuites", "TLS_AES_256_GCM_SHA384"],
        "client": ["-tls1_3", "-ciphersuites", "TLS_AES_128_GCM_SHA256"]},
    "tls13_sigalg_mismatch": {
        "server": ["-tls1_3"],
        "client": ["-tls1_3", "-sigalgs", "ed25519"]},
    "tls12_cipher_mismatch": {
        "server": ["-tls1_2", "-cipher", "ECDHE-RSA-AES128-GCM-SHA256"],
        "client": ["-tls1_2", "-cipher", "AES256-SHA"]},
    "tls12_version_mismatch": {
        "server": ["-tls1_2"],
        "client": ["-tls1_3"]},
}

ALERT_NUMBER = re.compile(r"SSL alert number (\d+)")
MSG_ALERT = re.compile(r"Alert \[length 0002\], (\w+) (\w+)")
ERROR_LINE = re.compile(r"error:([0-9A-F]+):(.+)$")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def one_run(spec: dict) -> dict:
    port = free_port()
    log = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False)
    server = subprocess.Popen(
        ["openssl", "s_server", "-accept", str(port), "-cert", CERT, "-key", KEY,
         "-www", *spec["server"]], stdout=log, stderr=subprocess.STDOUT, text=True)
    time.sleep(0.5)
    client = subprocess.run(
        ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-CAfile", CA, "-msg",
         *spec["client"]], input="", capture_output=True, text=True, timeout=20)
    time.sleep(0.2)
    server.terminate()
    try:
        server.wait(timeout=3)
    except subprocess.TimeoutExpired:
        server.kill()
    log.flush()
    server_text = pathlib.Path(log.name).read_text(errors="replace")
    pathlib.Path(log.name).unlink(missing_ok=True)
    stderr = client.stderr
    alert_match = MSG_ALERT.search(client.stdout + stderr)
    number_match = ALERT_NUMBER.search(stderr)
    error_lines = [line.strip() for line in stderr.splitlines() if "error:" in line]
    server_errors = [line.strip() for line in server_text.splitlines()
                     if "error:" in line or "ACCEPT" in line]

    def normal(line: str | None) -> str | None:
        """Drop the per-process thread id in front of error: so runs can be compared."""
        return line[line.find("error:"):] if line and "error:" in line else line

    return {
        "client_exit": client.returncode,
        "alert_number": int(number_match.group(1)) if number_match else None,
        "alert_line": alert_match.group(0) if alert_match else None,
        "alert_level": alert_match.group(1) if alert_match else None,
        "alert_name": alert_match.group(2) if alert_match else None,
        "client_error": normal(error_lines[0]) if error_lines else None,
        "server_error": normal(next((line for line in server_errors if "error:" in line),
                                    None)),
        "client_established": "New, (NONE)" not in client.stdout and "Cipher is (NONE)" not in client.stdout,
    }


def main() -> None:
    record: dict = {"runs_per_cell": RUNS, "cells": {}, "summary": {}}
    for name, spec in CELLS.items():
        runs = [one_run(spec) for _ in range(RUNS)]
        record["cells"][name] = runs
        numbers = [run["alert_number"] for run in runs]
        lines = [run["client_error"] for run in runs]
        servers = [run["server_error"] for run in runs]
        record["summary"][name] = {
            "runs": RUNS,
            "alert_number": numbers[0],
            "alert_number_consistent": len(set(numbers)) == 1,
            "alert_line": runs[0]["alert_line"],
            "alert_name": runs[0]["alert_name"],
            "client_exit": runs[0]["client_exit"],
            "client_error": lines[0],
            "client_error_consistent": len(set(lines)) == 1,
            "server_error": servers[0],
            "server_error_consistent": len(set(servers)) == 1,
            "established_runs": sum(1 for run in runs if run["client_established"]),
        }
        row = record["summary"][name]
        print(f"{name:26s} alert={row['alert_number']} line={row['alert_line']!r} "
              f"client={row['client_error']!r} server={row['server_error']!r}")
    h.write_result("03_cli.json", record)


if __name__ == "__main__":
    main()
