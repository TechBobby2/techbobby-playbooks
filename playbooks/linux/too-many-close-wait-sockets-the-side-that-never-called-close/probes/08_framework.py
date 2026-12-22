"""Run uvicorn (FastAPI) and gunicorn (Flask, sync worker) over loopback and read both endpoints.

    python3 probes/08_framework.py     # writes results/08_framework.json, about 45 s

Six cells x 5 runs, each against a real server subprocess:

  uvicorn_keepalive        GET /ok (HTTP/1.1 keep-alive), read the response, close
  uvicorn_slow_handler     GET /slow (async handler sleeps 0.5 s), close 0.1 s later
  uvicorn_slow_sync        GET /slow_sync (a plain def endpoint, run in the threadpool),
                           close 0.1 s later
  uvicorn_keepalive_idle   GET /ok, read the response, keep the socket open; uvicorn's
                           default timeout_keep_alive (5 s) closes the idle connection
  gunicorn_keepalive_held  GET /ok with Connection: keep-alive, read the response, keep the
                           socket open; gunicorn's sync worker force-closes every response
                           (resp.force_close()) and then lingers in util.close_graceful()
                           (shutdown(SHUT_WR), recv up to 2 s) before closing the fd
  gunicorn_slow_handler    GET /slow (the WSGI handler sleeps 0.5 s), close 0.1 s later

nginx is not installed in this container and cannot be installed without root or a package
source, so the proxy row is recorded as unmeasured.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time
from importlib import metadata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402

OUT = ROOT / "results" / "08_framework.json"
RUNS = 5
SETTLE_S = 0.15
HANDLER_SLEEP_S = 0.5
CLOSE_AFTER_S = 0.1
HOLD_S = 0.2
IDLE_LIMIT_S = 8.0
POLL_S = 0.02
TCP_READY_S = 0.03
UVICORN_TIMEOUT_KEEP_ALIVE_S = 5
GUNICORN_KEEPALIVE_S = 2

FASTAPI_APP = '''import asyncio
import time

from fastapi import FastAPI

app = FastAPI()


@app.get("/ok")
async def ok():
    return {"ok": True}


@app.get("/slow")
async def slow():
    await asyncio.sleep(0.5)
    return {"ok": True}


@app.get("/slow_sync")
def slow_sync():
    time.sleep(0.5)
    return {"ok": True}
'''

FLASK_APP = '''import time

from flask import Flask

app = Flask(__name__)


@app.get("/ok")
def ok():
    return "ok"


@app.get("/slow")
def slow():
    time.sleep(0.5)
    return "ok"
'''


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start(kind: str, workdir: pathlib.Path) -> tuple[subprocess.Popen, int]:
    port = free_port()
    env = dict(os.environ, PYTHONPATH=str(workdir))
    if kind == "uvicorn":
        cmd = [sys.executable, "-m", "uvicorn", "fastapp:app", "--host", "127.0.0.1",
               "--port", str(port), "--log-level", "warning"]
    else:
        cmd = [sys.executable, "-m", "gunicorn", "flaskapp:app", "--bind",
               f"127.0.0.1:{port}", "--workers", "1", "--worker-class", "sync",
               "--log-level", "warning"]
    proc = subprocess.Popen(cmd, cwd=str(workdir), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return proc, port
        except OSError:
            time.sleep(0.05)
    proc.kill()
    raise RuntimeError(f"{kind} did not start on port {port}")


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def snapshot(sp: int, cp: int) -> dict:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, sp, cp)

    def one(entries: list) -> dict:
        if not entries:
            return {"state": "none", "held": False, "inode": 0}
        entry = entries[0]
        return {"state": entry.state, "held": entry.held, "inode": entry.inode}

    return {"server": one(server), "client": one(client)}


def parent_pid(pid: int) -> int:
    try:
        fields = pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return int(fields[1])
    except (OSError, IndexError, ValueError):
        return 0


def descends_from(pid: int, ancestor: int) -> bool:
    seen = 0
    while pid > 1 and seen < 16:
        if pid == ancestor:
            return True
        pid = parent_pid(pid)
        seen += 1
    return False


def owner_check(inode: int, comm_wanted: str) -> dict:
    owners = cw.find_owners(inode) if inode else []
    if not owners:
        return {"owner_found": False, "owner_comm": None, "owner_is_probe": None,
                "owner_below_probe": None}
    pid, comm, _fd = owners[0]
    return {"owner_found": True, "owner_comm": comm, "owner_is_probe": pid == os.getpid(),
            "owner_below_probe": descends_from(pid, os.getpid()),
            "owner_expected_comm": comm == comm_wanted}


def http_get(sock: socket.socket, path: str) -> dict:
    sock.sendall(f"GET {path} HTTP/1.1\r\nHost: t\r\nConnection: keep-alive\r\n\r\n".encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += sock.recv(65536)
    head, _, rest = buf.partition(b"\r\n\r\n")
    lower = head.lower()
    if b"transfer-encoding: chunked" in lower:
        while True:
            while b"\r\n" not in rest:
                rest += sock.recv(65536)
            size_line, _, rest = rest.partition(b"\r\n")
            size = int(size_line.split(b";")[0], 16)
            while len(rest) < size + 2:
                rest += sock.recv(65536)
            rest = rest[size + 2:]
            if size == 0:
                break
    else:
        match = re.search(rb"content-length:\s*(\d+)", lower)
        length = int(match.group(1)) if match else 0
        while len(rest) < length:
            rest += sock.recv(65536)
    connection = re.search(rb"^connection:\s*(\S+)", lower, re.M)
    return {"status": int(head.split()[1]),
            "connection": connection.group(1).decode().lower() if connection else None}


def wait_server_not_held(sp: int, cp: int, since: float) -> float:
    """Milliseconds until the server row is no longer an fd-held row (closed or inode 0)."""
    while time.perf_counter() - since < IDLE_LIMIT_S:
        rows = cw.parse_proc_net_tcp()
        server, _client = cw.find_pair(rows, sp, cp)
        if not server or not server[0].held:
            return (time.perf_counter() - since) * 1000
        time.sleep(POLL_S)
    raise TimeoutError("the server row stayed held")


def wait_server_not_established(sp: int, cp: int, since: float) -> float:
    while time.perf_counter() - since < IDLE_LIMIT_S:
        rows = cw.parse_proc_net_tcp()
        server, _client = cw.find_pair(rows, sp, cp)
        if not server or server[0].state != "ESTABLISHED":
            return (time.perf_counter() - since) * 1000
        time.sleep(POLL_S)
    raise TimeoutError("the server row never left ESTABLISHED")


def close_client(client: socket.socket) -> None:
    try:
        client.close()
    except OSError:
        pass


def run_cell(kind: str, port: int, cell: str) -> dict:
    comm = "python3"
    client = socket.create_connection(("127.0.0.1", port), timeout=3)
    client.settimeout(3)
    cp = client.getsockname()[1]
    try:
        if cell == "uvicorn_keepalive":
            info = http_get(client, "/ok")
            time.sleep(0.02)
            client.close()
            time.sleep(SETTLE_S)
            snap = snapshot(port, cp)
            return {"during": snap, "after": None,
                    "extra": {"status": info["status"], "connection_header": info["connection"]}}
        if cell in ("uvicorn_slow_handler", "uvicorn_slow_sync", "gunicorn_slow_handler"):
            path = "/slow_sync" if cell == "uvicorn_slow_sync" else "/slow"
            client.sendall(f"GET {path} HTTP/1.1\r\nHost: t\r\n\r\n".encode())
            time.sleep(CLOSE_AFTER_S)
            client.close()
            time.sleep(SETTLE_S)
            during = snapshot(port, cp)
            owners = owner_check(during["server"]["inode"], comm) if during["server"]["held"] else {}
            time.sleep(HANDLER_SLEEP_S + 0.1)
            after = snapshot(port, cp)
            return {"during": during, "after": after, "extra": owners}
        if cell == "uvicorn_keepalive_idle":
            info = http_get(client, "/ok")
            since = time.perf_counter()
            ms = wait_server_not_established(port, cp, since)
            time.sleep(SETTLE_S)
            snap = snapshot(port, cp)
            clients = owner_check(snap["client"]["inode"], comm) if snap["client"]["held"] else {}
            client.close()
            return {"during": snap, "after": None,
                    "extra": {"status": info["status"], "connection_header": info["connection"],
                              **clients}, "close_ms": round(ms, 2)}
        if cell == "gunicorn_keepalive_held":
            info = http_get(client, "/ok")
            since = time.perf_counter()
            time.sleep(HOLD_S)
            during = snapshot(port, cp)
            extra = {"status": info["status"], "connection_header": info["connection"]}
            if during["server"]["held"]:
                owner = owner_check(during["server"]["inode"], comm)
                extra["server_owner_comm"] = owner.get("owner_comm")
                extra["server_owner_below_probe"] = owner.get("owner_below_probe")
            if during["client"]["held"]:
                client_owner = owner_check(during["client"]["inode"], comm)
                extra["client_owner_is_probe"] = client_owner.get("owner_is_probe")
            linger_ms = wait_server_not_held(port, cp, since)
            time.sleep(SETTLE_S)
            after = snapshot(port, cp)
            client.close()
            return {"during": during, "after": after, "extra": extra,
                    "close_ms": round(linger_ms, 2)}
    finally:
        close_client(client)
    raise ValueError(cell)


CELLS = [
    ("uvicorn_keepalive", "uvicorn", "FastAPI on uvicorn: GET /ok keep-alive, read the response, close",
     "client read + close; uvicorn reads EOF and closes the connection"),
    ("uvicorn_slow_handler", "uvicorn",
     "FastAPI async handler sleeps 0.5 s; client closes 0.1 s after the GET",
     "client GET /slow + close at 0.1 s; the handler is still awaiting sleep"),
    ("uvicorn_slow_sync", "uvicorn",
     "FastAPI plain def endpoint (threadpool) sleeps 0.5 s; client closes 0.1 s after the GET",
     "client GET /slow_sync + close at 0.1 s; the endpoint thread is still sleeping"),
    ("uvicorn_keepalive_idle", "uvicorn",
     "Client reads the keep-alive response and holds the socket open; uvicorn's timeout_keep_alive (5 s) closes it",
     "client holds the idle keep-alive socket open until the server closes"),
    ("gunicorn_keepalive_held", "gunicorn",
     "gunicorn sync worker force-closes every response; a client that asked keep-alive and holds the socket open sits in CLOSE_WAIT",
     "client sends Connection: keep-alive, reads the response and holds the socket open 0.2 s"),
    ("gunicorn_slow_handler", "gunicorn",
     "Flask handler sleeps 0.5 s; client closes 0.1 s after the GET",
     "client GET /slow + close at 0.1 s; the sync worker is still inside the handler"),
]


def simple(entry: dict | None) -> dict | None:
    if entry is None:
        return None
    return {side: {"state": entry[side]["state"], "held": entry[side]["held"]}
            for side in ("server", "client")}


def signature(result: dict) -> str:
    return json.dumps({"during": simple(result["during"]), "after": simple(result["after"]),
                       "extra": result["extra"]}, sort_keys=True)


def main() -> None:
    import fastapi
    import gunicorn
    import uvicorn
    flask_version = metadata.version("flask")

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="fwapp-"))
    (workdir / "fastapp.py").write_text(FASTAPI_APP, encoding="utf-8")
    (workdir / "flaskapp.py").write_text(FLASK_APP, encoding="utf-8")

    record_cells: dict = {}
    for name, kind, label, trigger in CELLS:
        proc, port = start(kind, workdir)
        try:
            results = [run_cell(kind, port, name) for _ in range(RUNS)]
        finally:
            stop(proc)
        first = results[0]
        identical = sum(1 for r in results if signature(r) == signature(first))
        entry = {
            "group": "framework",
            "stack": f"FastAPI {fastapi.__version__} on uvicorn {uvicorn.__version__}" if kind == "uvicorn"
                     else f"Flask {flask_version} on gunicorn {gunicorn.__version__}, sync worker",
            "server": first["during"]["server"],
            "client": first["during"]["client"],
            "after": None if first["after"] is None else {
                "server": first["after"]["server"], "client": first["after"]["client"]},
            "extra": first["extra"],
            "runs": RUNS,
            "identical_runs": identical,
        }
        if "close_ms" in first:
            values_ms = [r["close_ms"] for r in results]
            values_ms.sort()
            entry["close_ms"] = {
                "median": round(values_ms[len(values_ms) // 2], 2) if len(values_ms) % 2 else
                round((values_ms[len(values_ms) // 2 - 1] + values_ms[len(values_ms) // 2]) / 2, 2),
                "min": min(values_ms), "max": max(values_ms), "values": values_ms}
        record_cells[name] = entry
        print(f"{name:24} server={entry['server']['state']:11} held={str(entry['server']['held']):5} "
              f"client={entry['client']['state']:11} held={str(entry['client']['held']):5} "
              f"identical={identical}/{RUNS}"
              + (f" close_ms={entry['close_ms']}" if "close_ms" in entry else "")
              + (f" extra={entry['extra']}" if entry["extra"] else "")
              + (f" after={entry['after']}" if entry["after"] else ""))

    source_facts = {}
    try:
        import inspect
        import uvicorn.protocols.http.h11_impl as h11_impl
        import gunicorn.workers.sync as gunicorn_sync
        import gunicorn.util as gunicorn_util
        lines, first_line = inspect.getsourcelines(h11_impl.H11Protocol.eof_received)
        source_facts["uvicorn_eof_received"] = (
            f"uvicorn/protocols/http/h11_impl.py:{first_line}: "
            + " ".join(line.strip() for line in lines))
        lines, first_line = inspect.getsourcelines(gunicorn_sync.SyncWorker.handle_request)
        force = [f"gunicorn/workers/sync.py:{first_line + i}: {line.strip()}"
                 for i, line in enumerate(lines) if "force_close()" in line]
        source_facts["gunicorn_sync_force_close"] = force[0] if force else ""
        lines, first_line = inspect.getsourcelines(gunicorn_sync.SyncWorker.handle)
        graceful = [f"gunicorn/workers/sync.py:{first_line + i}: {line.strip()}"
                    for i, line in enumerate(lines) if "close_graceful(" in line]
        source_facts["gunicorn_sync_close_graceful"] = graceful[-1] if graceful else ""
        lines, first_line = inspect.getsourcelines(gunicorn_util.close_graceful)
        source_facts["gunicorn_close_graceful"] = (
            f"gunicorn/util.py:{first_line}: {lines[0].strip()}")
    except Exception as exc:                       # noqa: BLE001 - recorded, not hidden
        source_facts["error"] = f"{type(exc).__name__}: {exc}"

    nginx_installed = any(pathlib.Path(p).exists() for p in
                          ("/usr/sbin/nginx", "/usr/local/sbin/nginx")) or bool(
        os.popen("command -v nginx 2>/dev/null").read().strip())
    record = {
        "meta": {
            "runs_each": RUNS,
            "runs_total": RUNS * len(CELLS),
            "cells": len(CELLS),
            "settle_ms": int(SETTLE_S * 1000),
            "handler_sleep_s": HANDLER_SLEEP_S,
            "close_after_s": CLOSE_AFTER_S,
            "hold_s": HOLD_S,
            "poll_ms": int(POLL_S * 1000),
            "idle_limit_s": int(IDLE_LIMIT_S),
            "uvicorn_version": uvicorn.__version__,
            "uvicorn_default_timeout_keep_alive_s": UVICORN_TIMEOUT_KEEP_ALIVE_S,
            "fastapi_version": fastapi.__version__,
            "gunicorn_version": gunicorn.__version__,
            "gunicorn_default_keepalive_s": GUNICORN_KEEPALIVE_S,
            "flask_version": flask_version,
            "nginx_installed": nginx_installed,
            "nginx_measured": False,
            "nginx_note": "not installed in this container; no package source or root to install it",
        },
        "cells": record_cells,
        "source_facts": source_facts,
        "summary": {
            "identical_cells": sum(1 for c in record_cells.values() if c["identical_runs"] == RUNS),
            "close_wait_cells": sum(1 for c in record_cells.values()
                                    if "CLOSE_WAIT" in (c["server"]["state"], c["client"]["state"])),
        },
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {record['meta']['cells']} cells x {RUNS} runs = "
          f"{record['meta']['runs_total']} runs; identical cells "
          f"{record['summary']['identical_cells']}; CLOSE_WAIT cells "
          f"{record['summary']['close_wait_cells']}; nginx installed: {nginx_installed}")


if __name__ == "__main__":
    main()
