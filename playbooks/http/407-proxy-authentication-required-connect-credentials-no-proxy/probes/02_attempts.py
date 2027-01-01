#!/usr/bin/env python3
"""Experiment A: five clients, one 407 proxy, plain HTTP and HTTPS CONNECT, five runs each."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_attempts.json"
CHILD = ROOT / "sandbox" / "client_child.py"
sys.path.insert(0, str(ROOT / "sandbox"))
import lab  # noqa: E402

CLIENTS = ["requests", "httpx", "urllib", "aiohttp", "curl"]
SCHEMES = ["http", "https"]
RUNS = 5


def norm(text: str) -> str:
    text = re.sub(r"port=\d+", "port=<port>", text)
    text = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:<port>", text)
    return " ".join(text.split())


def run_child(client: str, url: str, proxy_url: str) -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    done = subprocess.run([sys.executable, str(CHILD), f"client={client}", "mode=request",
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
                "message": norm(result["exc_msg"]), "chain": [norm(x) for x in result.get("chain", [])]}
    return {"kind": "exit", "rc": result["rc"], "stderr": norm(result["stderr_last"]),
            "body": result.get("body", "")}


def main() -> None:
    http = lab.Origin()
    https = lab.Origin(tls=True)
    proxy = lab.Proxy("user:p@ss")
    cells = {}
    total = 0
    try:
        for client in CLIENTS:
            for scheme in SCHEMES:
                target = (https if scheme == "https" else http).url("/x")
                runs = []
                for _ in range(RUNS):
                    proxy.log.clear()
                    result = run_child(client, target, proxy.url())
                    entries = list(proxy.log)
                    wire = {
                        "requests_to_proxy": len(entries),
                        "line": norm(entries[0]["line"]) if entries else "",
                        "headers": entries[0]["headers"] if entries else [],
                        "proxy_authorization": entries[0]["proxy_authorization"] if entries else None,
                    }
                    runs.append({"outcome": outcome_of(result), "wire": wire})
                total += len(runs)
                first = json.dumps(runs[0], sort_keys=True)
                identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == first)
                key = f"{client}_{scheme}"
                cells[key] = {"client": client, "scheme": scheme,
                              "outcome": runs[0]["outcome"], "wire": runs[0]["wire"],
                              "identical_runs": identical}
                print(f"{key:16} identical {identical}/{RUNS}  {runs[0]['wire']['line']}")
                print(f"{'':16}   -> {json.dumps(runs[0]['outcome'])[:160]}")
    finally:
        proxy.close()
        http.close()
        https.close()
    order = [f"{client}_{scheme}" for client in CLIENTS for scheme in SCHEMES]
    results_kinds = [cells[key]["outcome"]["kind"] for key in order]
    summary = {
        "clients": len(CLIENTS), "schemes": len(SCHEMES), "cases": len(order), "runs_each": RUNS,
        "total_runs": total,
        "identical_cells": sum(1 for key in order if cells[key]["identical_runs"] == RUNS),
        "status_cells": results_kinds.count("status"),
        "exception_cells": results_kinds.count("exception") + results_kinds.count("http_error"),
        "exit_cells": results_kinds.count("exit"),
        "https_exit_cells": sum(1 for key in order if key.endswith("https")
                                and cells[key]["outcome"]["kind"] in ("exception", "http_error", "exit")),
        "http_status_cells": sum(1 for key in order if key.endswith("http")
                                 and cells[key]["outcome"]["kind"] == "status"),
    }
    record = {"meta": {"runs_each": RUNS, "clients": CLIENTS, "schemes": SCHEMES},
              "order": order, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
