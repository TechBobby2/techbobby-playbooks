#!/usr/bin/env python3
"""Experiment B: credentials on the wire — percent-encoding, wrong passwords, challenge-response."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_credentials.json"
CHILD = ROOT / "sandbox" / "client_child.py"
sys.path.insert(0, str(ROOT / "sandbox"))
import lab  # noqa: E402

CLIENTS = ["requests", "httpx", "urllib", "aiohttp", "curl"]
SCHEMES = ["http", "https"]
STATES = ["encoded_ok", "wrong"]
RUNS = 5
USERINFO = {"encoded_ok": "user:p%40ss", "wrong": "user:wrong"}


def norm(text: str) -> str:
    text = re.sub(r"port=\d+", "port=<port>", text)
    text = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<port>", text)
    return " ".join(text.split())


def run_child(client: str, url: str, proxy_url: str, mode: str = "request") -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    done = subprocess.run([sys.executable, str(CHILD), f"client={client}", f"mode={mode}",
                           f"url={url}", f"proxy={proxy_url}"],
                          capture_output=True, text=True, timeout=40, env=env, cwd=str(ROOT / "sandbox"))
    if done.returncode != 0:
        raise SystemExit(f"{client}: exit {done.returncode} {done.stderr[-300:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


def outcome_of(result: dict) -> dict:
    if result["outcome"] == "status":
        return {"kind": "status", "status": result["status"], "body": result["body"]}
    if result["outcome"] == "http_error":
        return {"kind": "http_error", "status": result["status"], "exc_type": result["exc_type"],
                "message": result["exc_msg"]}
    if result["outcome"] == "exception":
        return {"kind": "exception", "exc_type": result["exc_type"],
                "message": norm(result["exc_msg"])}
    return {"kind": "exit", "rc": result["rc"], "stderr": norm(result["stderr_last"]),
            "body": result.get("body", "")}


def main() -> None:
    http = lab.Origin()
    https = lab.Origin(tls=True)
    proxy = lab.Proxy("user:p@ss")
    cells = {}
    total = 0

    def cell(key: str, runs: list[dict]) -> None:
        nonlocal total
        total += len(runs)
        first = json.dumps(runs[0], sort_keys=True)
        identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == first)
        cells[key] = {**runs[0], "identical_runs": identical}
        print(f"{key:28} {identical}/{RUNS}  {json.dumps(runs[0])[:150]}")

    try:
        for state in STATES:
            for client in CLIENTS:
                for scheme in SCHEMES:
                    target = (https if scheme == "https" else http).url("/x")
                    proxy_url = proxy.url(USERINFO[state])
                    runs = []
                    for _ in range(RUNS):
                        proxy.log.clear()
                        result = run_child(client, target, proxy_url)
                        entries = list(proxy.log)
                        runs.append({
                            "outcome": outcome_of(result),
                            "requests_to_proxy": len(entries),
                            "token": entries[0]["auth_token"] if entries else None,
                            "auth_ok": entries[0]["auth_ok"] if entries else None,
                        })
                    cell(f"{state}_{client}_{scheme}", runs)
        for _ in range(RUNS):
            proxy.log.clear()
            result = run_child("urllib", http.url("/x"), proxy.url(), mode="handler")
            entries = list(proxy.log)
            tokens = [entry["auth_token"] for entry in entries]
            runs_holder = {
                "outcome": outcome_of(result), "requests_to_proxy": len(entries),
                "token": tokens[0] if tokens else None, "second_token": tokens[1] if len(tokens) > 1 else None,
                "auth_ok_first": entries[0]["auth_ok"] if entries else None,
            }
            if "handler_runs" not in locals():
                handler_runs = []
            handler_runs.append(runs_holder)
        cell("handler_urllib_http", handler_runs)
    finally:
        proxy.close()
        http.close()
        https.close()

    order = ([f"{state}_{client}_{scheme}" for state in STATES for client in CLIENTS
              for scheme in SCHEMES] + ["handler_urllib_http"])
    encoded = [key for key in order if key.startswith("encoded_ok")]
    wrong = [key for key in order if key.startswith("wrong")]
    summary = {
        "clients": len(CLIENTS), "schemes": len(SCHEMES), "states": len(STATES),
        "cases": len(order), "runs_each": RUNS, "total_runs": total,
        "identical_cells": sum(1 for key in order if cells[key]["identical_runs"] == RUNS),
        "encoded_ok_cells": len(encoded),
        "encoded_ok_success": sum(1 for key in encoded if cells[key]["outcome"].get("status") == 200),
        "encoded_token_seen": cells["encoded_ok_requests_http"]["token"],
        "encoded_requests_proxy": cells["encoded_ok_requests_http"]["requests_to_proxy"],
        "wrong_http_status_407": sum(1 for key in wrong if key.endswith("http")
                                     and cells[key]["outcome"].get("status") == 407),
        "wrong_https_raised": sum(1 for key in wrong if key.endswith("https")
                                  and cells[key]["outcome"]["kind"] in ("exception", "exit")),
        "handler_requests": cells["handler_urllib_http"]["requests_to_proxy"],
        "handler_first_auth": cells["handler_urllib_http"]["auth_ok_first"],
        "handler_status": cells["handler_urllib_http"]["outcome"].get("status"),
    }
    record = {"meta": {"runs_each": RUNS, "clients": CLIENTS, "schemes": SCHEMES, "states": STATES},
              "order": order, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
