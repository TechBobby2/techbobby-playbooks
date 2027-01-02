#!/usr/bin/env python3
"""Experiment C driver: one FastAPI layout against a real uvicorn server.

    python3 app_lab.py <layout>
"""
from __future__ import annotations

import json
import socket
import sqlite3
import sys
import threading
import time
import warnings
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

warnings.filterwarnings("ignore")

import httpx                                                              # noqa: E402
import uvicorn                                                            # noqa: E402
from fastapi import Depends, FastAPI                                      # noqa: E402
from fastapi.responses import JSONResponse                                # noqa: E402

from lab import fresh_db                                                  # noqa: E402

LAYOUTS = ["module_conn", "shared_flag", "locked", "thread_local", "per_request", "dependency",
           "aiosqlite"]
SEQUENTIAL = 4
CONCURRENT = 16
CLIENTS = 8


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def build(layout: str, db_path: str):
    lifespan_cm = None
    state = {"threads": set(), "conns": 0, "dep_threads": set(), "endpoint_threads": set(),
             "connection_thread": None}
    lock = threading.Lock()
    local = threading.local()
    shared = (sqlite3.connect(db_path, check_same_thread=False)
              if layout in ("shared_flag", "locked") else None)
    module_conn = sqlite3.connect(db_path) if layout == "module_conn" else None
    if layout == "aiosqlite":
        from contextlib import asynccontextmanager

        import aiosqlite

        @asynccontextmanager
        async def lifespan(app):
            # aiosqlite runs the sqlite3 connection on a worker thread of its own; the
            # connector itself is called on that thread, so the default guard passes.
            conn = await aiosqlite.connect(db_path)
            await conn.execute("PRAGMA busy_timeout=5000")
            state["conns"] = 1
            state["connection_thread"] = conn._thread.ident                 # noqa: SLF001
            app.state.conn = conn
            try:
                yield
            finally:
                await conn.close()

        lifespan_cm = lifespan
    app = FastAPI(lifespan=lifespan_cm)

    @app.exception_handler(Exception)
    def any_exception(request, exc):
        return JSONResponse(status_code=500,
                            content={"detail": f"{type(exc).__name__}: {exc}"})

    def get_db():
        conn = sqlite3.connect(db_path, check_same_thread=False)
        state["dep_threads"].add(threading.get_ident())
        try:
            yield conn
        finally:
            conn.close()

    def work(conn) -> int:
        conn.execute("INSERT INTO items(name) VALUES ('r')")
        conn.commit()
        return conn.execute("SELECT count(*) FROM items").fetchone()[0]

    if layout == "aiosqlite":
        @app.get("/add")
        async def add():
            state["threads"].add(threading.get_ident())
            conn = app.state.conn
            await conn.execute("INSERT INTO items(name) VALUES ('r')")
            await conn.commit()
            cursor = await conn.execute("SELECT count(*) FROM items")
            row = await cursor.fetchone()
            await cursor.close()
            return {"n": row[0]}
    elif layout == "dependency":
        @app.get("/add")
        def add(conn=Depends(get_db)):
            state["threads"].add(threading.get_ident())
            state["endpoint_threads"].add(threading.get_ident())
            return {"n": work(conn)}
    else:
        @app.get("/add")
        def add():
            state["threads"].add(threading.get_ident())
            if layout == "module_conn":
                return {"n": work(module_conn)}
            if layout == "shared_flag":
                return {"n": work(shared)}
            if layout == "locked":
                with lock:
                    return {"n": work(shared)}
            if layout == "thread_local":
                conn = getattr(local, "conn", None)
                if conn is None:
                    conn = sqlite3.connect(db_path)
                    conn.execute("PRAGMA busy_timeout=5000")
                    local.conn = conn
                    with lock:
                        state["conns"] += 1
                return {"n": work(conn)}
            if layout == "per_request":
                conn = sqlite3.connect(db_path)
                conn.execute("PRAGMA busy_timeout=5000")
                with lock:
                    state["conns"] += 1
                try:
                    return {"n": work(conn)}
                finally:
                    conn.close()
            raise SystemExit("unreachable")

    return app, state


def main() -> None:
    layout = sys.argv[1]
    if layout not in LAYOUTS:
        raise SystemExit(f"unknown layout {layout!r}")
    db_path = fresh_db()
    app, state = build(layout, db_path)
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical",
                            access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.02)
    base = f"http://127.0.0.1:{port}"
    sequential = []
    errors = Counter()
    with httpx.Client(timeout=30, limits=httpx.Limits(max_connections=64,
                                                    max_keepalive_connections=0)) as client:
        for _ in range(SEQUENTIAL):
            response = client.get(base + "/add")
            sequential.append(response.status_code)
            if response.status_code != 200:
                errors[f"{response.status_code} {response.json()['detail'][:70]}"] += 1

        def one(_index: int) -> int:
            response = client.get(base + "/add")
            if response.status_code != 200:
                errors[f"{response.status_code} {response.json()['detail'][:70]}"] += 1
            return response.status_code

        with ThreadPoolExecutor(max_workers=CLIENTS) as pool:
            concurrent = list(pool.map(one, range(CONCURRENT)))
    server.should_exit = True
    thread.join(timeout=10)
    check = sqlite3.connect(db_path)
    rows = check.execute("SELECT count(*) FROM items").fetchone()[0]
    check.close()
    record = {
        "layout": layout,
        "sequential": sequential,
        "concurrent_200": concurrent.count(200),
        "concurrent_500": concurrent.count(500),
        "errors": dict(errors),
        "rows": rows,
        "worker_threads": len(state["threads"]),
        "thread_ids": sorted(state["threads"]),
        "connection_thread": state["connection_thread"],
        "connection_on_handler_thread": (state["connection_thread"] in state["threads"]
                                         if state["connection_thread"] is not None else None),
        "connections": state["conns"] if layout in ("thread_local", "per_request", "aiosqlite")
        else None,
        "dependency_threads": len(state["dep_threads"]) if layout == "dependency" else None,
        "same_thread_in_dependency": (state["dep_threads"] == state["endpoint_threads"])
        if layout == "dependency" else None,
        "expected_rows": SEQUENTIAL + CONCURRENT,
    }
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
