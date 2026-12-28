#!/usr/bin/env python3
"""POST across 301/302/303/307/308, for five HTTP clients and Chromium's form submit."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_methods.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

CODES = (301, 302, 303, 307, 308)
RUNS = 5
BODY = "a=1"


def requests_post(url: str) -> dict:
    import requests
    try:
        response = requests.post(url, data=BODY, timeout=15)
        return {"ok": True, "final_status": response.status_code, **response.json()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__module__}.{type(exc).__name__}"}


def httpx_post(url: str) -> dict:
    import httpx
    try:
        with httpx.Client(follow_redirects=True, timeout=15) as client:
            response = client.post(url, content=BODY)
            return {"ok": True, "final_status": response.status_code, **response.json()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__module__}.{type(exc).__name__}"}


def aiohttp_post(url: str) -> dict:
    import aiohttp

    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.post(url, data=BODY.encode(),
                                    timeout=aiohttp.ClientTimeout(total=15)) as response:
                return {"ok": True, "final_status": response.status, **await response.json()}

    try:
        return asyncio.run(go())
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__module__}.{type(exc).__name__}"}


def urllib_post(url: str) -> dict:
    import urllib.request
    import urllib.error
    request = urllib.request.Request(url, data=BODY.encode(), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read())
            return {"ok": True, "final_status": response.status, **payload}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "final_status": exc.code,
                "error": f"urllib.error.HTTPError {exc.code}"}


def curl_post(url: str) -> dict:
    done = subprocess.run(["curl", "-sS", "-L", "-d", BODY, url],
                          capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        return {"ok": False, "error": done.stderr.strip()[:120]}
    payload = json.loads(done.stdout)
    return {"ok": True, "final_status": 200, **payload}


CLIENTS = {"requests": requests_post, "httpx": httpx_post, "aiohttp": aiohttp_post,
           "urllib": urllib_post, "curl": curl_post}


def strip(row: dict) -> dict:
    return {k: row.get(k) for k in ("ok", "method", "body", "content_type", "final_status",
                                    "error")}


def main() -> None:
    server, port = lab.serve("A")
    base = f"http://127.0.0.1:{port}"
    record = {"meta": {"clients": 6, "codes": list(CODES), "runs_each": RUNS, "body": BODY},
              "post": {}, "get": {}}
    for name, fn in CLIENTS.items():
        record["post"][name] = {}
        for code in CODES:
            url = f"{base}/r/{code}/127.0.0.1:{port}/echo"
            runs = [strip(fn(url)) for _ in range(RUNS)]
            keys = [json.dumps(run, sort_keys=True) for run in runs]
            first = runs[0]
            first["identical"] = keys.count(keys[0])
            record["post"][name][str(code)] = first
            print(name, code, first["ok"], first.get("method"), repr(first.get("body")),
                  first.get("content_type"), first.get("error"), f"{first['identical']}/5")

    # GET across the same codes: everybody follows and stays GET
    def get_ok(name: str, code: int) -> dict:
        url = f"{base}/r/{code}/127.0.0.1:{port}/echo"
        if name == "requests":
            r = __import__("requests").get(url, timeout=15)
            return {"ok": r.status_code == 200, "method": r.json()["method"]}
        if name == "httpx":
            import httpx
            with httpx.Client(follow_redirects=True, timeout=15) as c:
                r = c.get(url)
                return {"ok": r.status_code == 200, "method": r.json()["method"]}
        if name == "aiohttp":
            import aiohttp

            async def go():
                async with aiohttp.ClientSession() as s:
                    async with s.get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
                        return {"ok": r.status == 200, "method": (await r.json())["method"]}
            return asyncio.run(go())
        if name == "urllib":
            import urllib.request
            with urllib.request.urlopen(url, timeout=15) as r:
                return {"ok": r.status == 200, "method": json.loads(r.read())["method"]}
        done = subprocess.run(["curl", "-sS", "-L", url], capture_output=True, text=True)
        return {"ok": done.returncode == 0, "method": json.loads(done.stdout)["method"]}

    for name in CLIENTS:
        record["get"][name] = {}
        for code in CODES:
            runs = [get_ok(name, code) for _ in range(RUNS)]
            record["get"][name][str(code)] = {"ok": all(r["ok"] for r in runs),
                                              "method": runs[0]["method"],
                                              "identical": RUNS if len({json.dumps(r, sort_keys=True) for r in runs}) == 1 else 0}
    record["get"]["all_ok"] = all(cell["ok"] and cell["method"] == "GET"
                                  for name in CLIENTS for cell in record["get"][name].values())

    # Chromium form submit: a real POST navigation through each code
    from playwright.sync_api import sync_playwright
    record["post"]["chromium"] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for code in CODES:
            runs = []
            for _ in range(RUNS):
                context = browser.new_context()
                page = context.new_page()
                page.goto(f"{base}/form", wait_until="load")
                page.evaluate("(code) => { document.getElementById('form').action = "
                              "`/formpost/${code}/echo`; }", code)
                with page.expect_navigation(wait_until="load"):
                    page.evaluate("() => document.getElementById('form').submit()")
                text = page.inner_text("body")
                payload = json.loads(text)
                runs.append({"ok": True, "method": payload["method"], "body": payload["body"],
                             "content_type": payload["content_type"], "final_status": 200})
                context.close()
            keys = [json.dumps(run, sort_keys=True) for run in runs]
            first = runs[0]
            first["identical"] = keys.count(keys[0])
            record["post"]["chromium"][str(code)] = first
            print("chromium", code, first["method"], repr(first["body"]),
                  first.get("content_type"), f"{first['identical']}/5")
        browser.close()

    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("GET all followed as GET:", record["get"]["all_ok"])
    server.shutdown()


if __name__ == "__main__":
    main()
