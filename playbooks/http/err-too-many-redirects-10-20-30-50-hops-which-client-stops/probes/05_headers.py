#!/usr/bin/env python3
"""Which client forwards Authorization and Cookie across a 302 to another port or host."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_headers.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

RUNS = 5
HEADERS = {"Authorization": "Bearer s", "Cookie": "sid=1"}


def requests_get(url: str) -> dict:
    import requests
    response = requests.get(url, headers=HEADERS, timeout=15)
    return response.json()


def httpx_get(url: str) -> dict:
    import httpx
    with httpx.Client(follow_redirects=True, timeout=15) as client:
        response = client.get(url, headers=HEADERS)
        return response.json()


def aiohttp_get(url: str) -> dict:
    import aiohttp

    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=HEADERS,
                                   timeout=aiohttp.ClientTimeout(total=15)) as response:
                return await response.json()

    return asyncio.run(go())


def urllib_get(url: str) -> dict:
    import urllib.request
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read())


def curl_get(url: str) -> dict:
    done = subprocess.run(["curl", "-sS", "-L", "-H", "Authorization: Bearer s",
                           "-H", "Cookie: sid=1", url], capture_output=True, text=True, timeout=30)
    return json.loads(done.stdout)


CLIENTS = {"requests": requests_get, "httpx": httpx_get, "aiohttp": aiohttp_get,
           "urllib": urllib_get, "curl": curl_get}


def main() -> None:
    server_a, port_a = lab.serve("A")
    server_b, port_b = lab.serve("B")
    server_c, port_c = lab.serve("C", "0.0.0.0")   # reached as 127.0.0.2:<port_c>
    targets = {
        "same_port": f"127.0.0.1:{port_a}",
        "other_port": f"127.0.0.1:{port_b}",
        "other_host": f"127.0.0.2:{port_c}",
    }
    record = {"meta": {"clients": 5, "runs_each": RUNS, "code": 302,
                       "header_sent": {"Authorization": "Bearer s", "Cookie": "sid=1"}},
              "cells": {}}
    for name, fn in CLIENTS.items():
        record["cells"][name] = {}
        for label, target in targets.items():
            url = f"http://127.0.0.1:{port_a}/r/302/{target}/echo"
            runs = [fn(url) for _ in range(RUNS)]
            keys = [json.dumps({"a": r["authorization"], "c": r["cookie"]}, sort_keys=True)
                    for r in runs]
            first = runs[0]
            record["cells"][name][label] = {
                "authorization_present": first["authorization"] is not None,
                "cookie_present": first["cookie"] is not None,
                "identical": keys.count(keys[0]),
            }
            print(name, label, "auth", first["authorization"] is not None,
                  "cookie", first["cookie"] is not None, f"{keys.count(keys[0])}/5")
    record["summary"] = {
        "strip_auth_other_port": [name for name, row in record["cells"].items()
                                  if not row["other_port"]["authorization_present"]],
        "keep_auth_other_port": [name for name, row in record["cells"].items()
                                 if row["other_port"]["authorization_present"]],
        "strip_auth_other_host": [name for name, row in record["cells"].items()
                                  if not row["other_host"]["authorization_present"]],
        "keep_auth_other_host": [name for name, row in record["cells"].items()
                                 if row["other_host"]["authorization_present"]],
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["summary"]))
    server_a.shutdown()
    server_b.shutdown()
    server_c.shutdown()


if __name__ == "__main__":
    main()
