"""nginx 1.26.3 in front of the wire server: what the compression filter does to five cells.

    python3 probes/08_nginx.py     # writes results/08_nginx.json

The binary is the Debian nginx 1.26.3 package (work/article84/.nginx/bin/nginx), run as the
current user on an ephemeral loopback port with gzip on, gzip_proxied any, gzip_min_length 1
and gzip_types including application/json. It proxies /c/ to the raw wire server. Each cell is
asked of the six clients seven times. For every cell and client the probe also reads the
response nginx wrote for that client's Accept-Encoding (status line, headers, body after
removing chunk framing), so an outcome is compared with the bytes that client actually
received from nginx, not with the upstream body.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import socket
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "08_nginx.json"
NGINX = ROOT / ".nginx" / "bin" / "nginx"
RUN_DIR = ROOT / ".nginx" / "run"
sys.path.insert(0, str(HERE))

import cells  # noqa: E402
import clients  # noqa: E402
from server import WireServer  # noqa: E402

RUNS_EACH = 7
PAYLOAD = cells.PAYLOAD
GZ = cells.gzip_bytes(PAYLOAD)

NGINX_CELLS = [
    {"name": "plain_identity", "header": None, "body": PAYLOAD,
     "label": "upstream: no Content-Encoding, plain JSON"},
    {"name": "gzip_valid", "header": "gzip", "body": GZ,
     "label": "upstream: Content-Encoding: gzip over a valid gzip stream"},
    {"name": "gzip_plain", "header": "gzip", "body": PAYLOAD,
     "label": "upstream: Content-Encoding: gzip over a plain JSON body"},
    {"name": "gzip_no_ce", "header": None, "body": GZ,
     "label": "upstream: gzip bytes with no Content-Encoding header"},
    {"name": "gzip_trunc_half", "header": "gzip", "body": GZ[: len(GZ) // 2],
     "label": "upstream: Content-Encoding: gzip, stream cut at half its length"},
]


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def write_config(wire_port: int, nginx_port: int, run_dir: pathlib.Path) -> pathlib.Path:
    for name in ("tmp_client", "tmp_proxy", "tmp_fastcgi", "tmp_uwsgi", "tmp_scgi"):
        (run_dir / name).mkdir(parents=True, exist_ok=True)
    conf = run_dir / "nginx.conf"
    conf.write_text(f"""worker_processes 1;
error_log {run_dir}/error.log warn;
pid {run_dir}/nginx.pid;
events {{ worker_connections 64; }}
http {{
    access_log off;
    client_body_temp_path {run_dir}/tmp_client;
    proxy_temp_path {run_dir}/tmp_proxy;
    fastcgi_temp_path {run_dir}/tmp_fastcgi;
    uwsgi_temp_path {run_dir}/tmp_uwsgi;
    scgi_temp_path {run_dir}/tmp_scgi;
    gzip on;
    gzip_proxied any;
    gzip_min_length 1;
    gzip_types application/json text/plain text/html application/octet-stream;
    server {{
        listen 127.0.0.1:{nginx_port};
        server_name 127.0.0.1;
        location /c/ {{
            proxy_pass http://127.0.0.1:{wire_port}/c/;
            proxy_http_version 1.1;
        }}
    }}
}}
""", encoding="utf-8")
    return conf


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.05)
    raise SystemExit(f"nginx did not start on port {port}")


def dechunk(body: bytes) -> bytes:
    """Remove Transfer-Encoding: chunked framing from a raw response body."""
    out = b""
    rest = body
    while rest:
        line, sep, tail = rest.partition(b"\r\n")
        if not sep:
            break
        try:
            size = int(line.split(b";")[0].strip(), 16)
        except ValueError:
            return body
        if size == 0:
            break
        out += tail[:size]
        rest = tail[size + 2:]
    return out


def raw_response(port: int, path: str, accept_encoding: str) -> dict:
    """One raw GET: status line, headers, and the de-framed body nginx wrote."""
    request = (f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
               f"Accept-Encoding: {accept_encoding}\r\nConnection: close\r\n\r\n").encode()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(request)
        data = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin1").split("\r\n")
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    framing = headers.get("transfer-encoding", "").lower()
    if "chunked" in framing:
        body = dechunk(body)
    return {
        "status_line": lines[0],
        "status": int(lines[0].split()[1]) if len(lines[0].split()) > 1 else 0,
        "content_encoding": headers.get("content-encoding"),
        "transfer_encoding": headers.get("transfer-encoding"),
        "content_length": headers.get("content-length"),
        "vary": headers.get("vary"),
        "connection": headers.get("connection"),
        "body_bytes": len(body),
        "body_sha16": hashlib.sha256(body).hexdigest()[:16],
        "starts_gzip": body[:2] == b"\x1f\x8b",
    }


def compact(outcome: dict) -> dict:
    keep = ("ok", "status", "error_type", "error_message", "returncode", "body_len",
            "body_sha256_16", "matches_payload", "is_payload_prefix", "starts_gzip", "code")
    return {key: outcome[key] for key in keep}


def main() -> None:
    version = subprocess.run([str(NGINX), "-v"], capture_output=True, text=True,
                             check=True).stderr.strip().replace("\n", " ")
    specs = {}
    for spec in NGINX_CELLS:
        body = spec["body"]
        specs[spec["name"]] = {
            "name": spec["name"], "group": "nginx", "label": spec["label"], "status": 200,
            "header": spec["header"], "framing": "length", "method": "GET", "chunk": 17,
            "body_len": len(body), "wire_len": len(body),
            "body_sha256": hashlib.sha256(body).hexdigest(),
            "wire_sha256": hashlib.sha256(body).hexdigest(),
            "body": body, "wire_body": body,
        }
    wire = WireServer(specs)
    wire_port = wire.start()
    nginx_port = free_port()
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    conf = write_config(wire_port, nginx_port, RUN_DIR)
    stdout_log = open(RUN_DIR / "stdout.log", "wb")   # noqa: SIM115 - closed after the run
    process = subprocess.Popen([str(NGINX), "-p", str(RUN_DIR), "-c", str(conf),
                                "-g", "daemon off;"],
                               stdout=stdout_log, stderr=subprocess.STDOUT)
    try:
        wait_port(nginx_port)
        base = f"http://127.0.0.1:{nginx_port}/c/"
        runs = {name: {c: [] for c in clients.CLIENTS} for name in specs}
        for _run in range(RUNS_EACH):
            for name in specs:
                for client in clients.CLIENTS:
                    runs[name][client].append(clients.run(client, f"{base}{client}/{name}"))
        advertised = wire.advertised()
        # What nginx wrote for each client's own Accept-Encoding, read with a raw socket.
        observed: dict[str, dict[str, dict]] = {name: {} for name in specs}
        for name in specs:
            for client in clients.CLIENTS:
                values = advertised[client]["values"]
                accept = next(iter(values)) if len(values) == 1 else "gzip"
                if accept == "(absent)":
                    accept = "identity"
                observed[name][client] = raw_response(nginx_port, f"/c/{client}/{name}", accept)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        stdout_log.close()
        wire.stop()

    payload = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "meta": {
            "nginx_version": version,
            "nginx_binary": str(NGINX.relative_to(ROOT)),
            "config": conf.read_text(encoding="utf-8"),
            "clients": list(clients.CLIENTS),
            "client_versions": clients.VERSIONS,
            "runs_each": RUNS_EACH,
            "cells": len(specs),
            "client_cells": len(specs) * len(clients.CLIENTS),
            "runs_total": len(specs) * len(clients.CLIENTS) * RUNS_EACH,
            "payload_len": len(PAYLOAD),
            "wire_port": wire_port, "nginx_port": nginx_port,
        },
        "accept_encoding": advertised,
        "observed_headers": observed,
        "cells": {},
    }
    identical_all = 0
    for name in specs:
        spec = specs[name]
        cell_out = {}
        counts: dict[str, int] = {}
        for client in clients.CLIENTS:
            rows = runs[name][client]
            raw = observed[name][client]
            for row in rows:
                row["code"] = clients.code(row, raw["body_sha16"], raw["body_bytes"])
            first = rows[0]
            key = ("ok", "status", "error_type", "error_message", "returncode", "body_len",
                   "body_sha256_16", "code")
            identical = all(tuple(row[k] for k in key) == tuple(first[k] for k in key)
                            for row in rows)
            identical_all += 1 if identical else 0
            codes = [row["code"] for row in rows]
            counts[first["code"]] = counts.get(first["code"], 0) + 1
            cell_out[client] = {
                "code": first["code"], "ok": first["ok"], "status": first["status"],
                "error_type": first["error_type"], "error_class": first["error_class"],
                "error_message": first["error_message"], "error_chain": first["error_chain"],
                "returncode": first["returncode"], "body_len": first["body_len"],
                "body_sha256_16": first["body_sha256_16"],
                "matches_payload": first["matches_payload"],
                "is_payload_prefix": first["is_payload_prefix"],
                "starts_gzip": first["starts_gzip"], "body_head": first["body_head"],
                "identical_runs": identical, "codes": codes, "runs": [compact(r) for r in rows],
            }
        payload["cells"][name] = {
            "group": "nginx", "label": spec["label"], "status": 200, "header": spec["header"],
            "body_len": spec["body_len"], "body_sha256_16": spec["body_sha256"][:16],
            "outcomes": cell_out, "counts": counts,
        }
    payload["summary"] = {"identical_client_cells": identical_all,
                          "client_cells": len(specs) * len(clients.CLIENTS)}
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{version}: cells={len(specs)} runs={payload['meta']['runs_total']} "
          f"identical={identical_all}/{payload['summary']['client_cells']}")
    for name in specs:
        print(f"  {name:16} {payload['cells'][name]['counts']}")
        for client in clients.CLIENTS:
            o = payload["cells"][name]["outcomes"][client]
            h = observed[name][client]
            print(f"      {client:9} code={o['code']:9} len={o['body_len']:3} "
                  f"client_err={o['error_type'] or '-':22} nginx: CE={h['content_encoding']} "
                  f"TE={h['transfer_encoding']} CL={h['content_length']} body={h['body_bytes']}")


if __name__ == "__main__":
    main()
