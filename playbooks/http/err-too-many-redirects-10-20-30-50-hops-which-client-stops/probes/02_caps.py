#!/usr/bin/env python3
"""Where each of six clients stops on a redirect chain and on a two-URL loop."""
from __future__ import annotations

import asyncio
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_caps.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

RUNS = 5


def error_of(exc: BaseException) -> dict:
    return {"module": type(exc).__module__, "name": type(exc).__name__,
            "message": str(exc)}


def hop_hits() -> int:
    return sum(1 for row in lab.EXTRA if row["path"].startswith("/hop/"))


def loop_hits() -> int:
    return sum(1 for row in lab.EXTRA if row["path"].startswith("/loop/"))


def urllib_run(url: str, limit: int | None = None) -> dict:
    import urllib.request
    import urllib.error

    class Handler(urllib.request.HTTPRedirectHandler):
        max_repeats = 4 if limit is None else limit
        max_redirections = 10 if limit is None else limit

    opener = urllib.request.build_opener(Handler())
    try:
        with opener.open(url, timeout=15) as response:
            body = response.read().decode()
            return {"ok": True, "status": response.status, "body": body.strip()}
    except urllib.error.HTTPError as exc:
        out = {"ok": False, "status": exc.code, "error": error_of(exc)}
        out["error"]["reason"] = str(exc.reason)
        return out
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": error_of(exc)}


def requests_run(url: str, limit: int | None = None) -> dict:
    import requests
    try:
        session = requests.Session()
        if limit is not None:
            session.max_redirects = limit
        response = session.get(url, timeout=15)
        return {"ok": True, "status": response.status_code, "body": response.text.strip()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": error_of(exc)}


def httpx_run(url: str, limit: int | None = None) -> dict:
    import httpx
    try:
        with httpx.Client(follow_redirects=True, timeout=15,
                          max_redirects=20 if limit is None else limit) as client:
            response = client.get(url)
            return {"ok": True, "status": response.status_code, "body": response.text.strip()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": error_of(exc)}


def aiohttp_run(url: str, limit: int | None = None) -> dict:
    import aiohttp

    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15),
                                   max_redirects=10 if limit is None else limit) as response:
                return {"ok": True, "status": response.status,
                        "body": (await response.text()).strip()}

    try:
        return asyncio.run(go())
    except Exception as exc:  # noqa: BLE001
        out = {"ok": False, "error": error_of(exc)}
        if hasattr(exc, "status"):
            out["error"]["status"] = exc.status
        return out


def curl_run(url: str, limit: int | None = None) -> dict:
    args = ["curl", "-sS", "-L", "-o", "/dev/null", "-w", "%{http_code} %{num_redirects}", url]
    if limit is not None:
        args[2:2] = ["--max-redirs", str(limit)]
    done = subprocess.run(args, capture_output=True, text=True, timeout=30)
    parts = done.stdout.strip().split()
    out = {"ok": done.returncode == 0, "returncode": done.returncode,
           "http_code": int(parts[0]) if parts else None,
           "num_redirects": int(parts[1]) if len(parts) > 1 else None,
           "stderr": done.stderr.strip()}
    if done.returncode != 0:
        out["error"] = {"module": "curl",
                        "name": "exit 47" if done.returncode == 47 else f"exit {done.returncode}",
                        "message": done.stderr.strip()}
    return out


def chromium_run(page, url: str) -> dict:
    try:
        response = page.goto(url, wait_until="load", timeout=20000)
        return {"ok": True, "status": response.status if response else None, "url": page.url}
    except Exception as exc:  # noqa: BLE001
        first = str(exc).splitlines()[0]
        match = re.search(r"(net::ERR_[A-Z_]+)", first)
        return {"ok": False,
                "error": {"module": "playwright",
                          "name": match.group(1) if match else "Error",
                          "message": first[:200]}}


def summarise(rows: list[dict]) -> dict:
    cleaned = []
    for row in rows:
        row = {k: v for k, v in row.items() if k not in ("hits", "loop_hits")}
        cleaned.append(json.dumps(row, sort_keys=True, ensure_ascii=False))
    distinct = len(set(cleaned))
    return {"runs": len(rows), "identical": RUNS if distinct == 1 else max(0, len(rows) - distinct + 1),
            "distinct": distinct}


def measure(name: str, run, base: str, browser=None) -> dict:
    def do(url: str) -> dict:
        lab.reset()
        if browser is None:
            out = run(url)
        else:
            context = browser.new_context()
            page = context.new_page()
            out = chromium_run(page, url)
            context.close()
        out["hits"] = hop_hits()
        return out

    fail_at = None
    for n in range(1, 61):
        result = do(f"{base}/hop/{n}")
        if not result["ok"]:
            fail_at = n
            break
    if fail_at is None:
        raise SystemExit(f"{name}: no failure up to 60")
    cap = fail_at - 1
    at_cap = [do(f"{base}/hop/{cap}") for _ in range(RUNS)]
    at_fail = [do(f"{base}/hop/{fail_at}") for _ in range(RUNS)]
    loop = []
    for _ in range(RUNS):
        lab.reset()
        if browser is None:
            result = run(f"{base}/loop/a")
        else:
            context = browser.new_context()
            page = context.new_page()
            result = chromium_run(page, f"{base}/loop/a")
            context.close()
        result["hits"] = hop_hits()
        result["loop_hits"] = loop_hits()
        loop.append(result)
    return {"cap": cap, "fail_at": fail_at,
            "at_cap": at_cap, "at_cap_summary": summarise(at_cap),
            "at_fail": at_fail, "at_fail_summary": summarise(at_fail),
            "loop": loop, "loop_summary": summarise(loop)}


def main() -> None:
    server, port = lab.serve("A")
    base = f"http://127.0.0.1:{port}"
    clients = {
        "urllib": urllib_run,
        "requests": requests_run,
        "httpx": httpx_run,
        "aiohttp": aiohttp_run,
        "curl": curl_run,
    }
    record = {"meta": {"clients": 6, "runs_each": RUNS, "scan": "chains of 1..60 redirects"},
              "clients": {}}
    for name, run in clients.items():
        record["clients"][name] = measure(name, run, base)
        row = record["clients"][name]
        print(f"{name}: cap={row['cap']} fail_at={row['fail_at']} "
              f"at_cap_identical={row['at_cap_summary']['identical']}/5 "
              f"at_fail_identical={row['at_fail_summary']['identical']}/5 "
              f"loop_hits={row['loop'][0]['loop_hits']} loop_ok={row['loop'][0]['ok']}")

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        record["clients"]["chromium"] = measure("chromium", None, base, browser)
        browser.close()
    row = record["clients"]["chromium"]
    print(f"chromium: cap={row['cap']} fail_at={row['fail_at']} "
          f"at_cap_identical={row['at_cap_summary']['identical']}/5 "
          f"at_fail_identical={row['at_fail_summary']['identical']}/5 "
          f"loop_hits={row['loop'][0]['loop_hits']} loop_ok={row['loop'][0]['ok']}")

    custom = {}
    for name, run, limit in (
        ("requests", lambda u: requests_run(u, 5), 5),
        ("httpx", lambda u: httpx_run(u, 3), 3),
        ("aiohttp", lambda u: aiohttp_run(u, 3), 3),
        ("curl", lambda u: curl_run(u, 3), 3),
        ("urllib", lambda u: urllib_run(u, 3), 3),
    ):
        cap = None
        fail = None
        for n in range(0, 15):
            out = run(f"{base}/hop/{n}")
            if not out["ok"]:
                fail = n
                break
            cap = n
        custom[name] = {"limit": limit, "cap": cap, "fail_at": fail}
        print("custom", name, custom[name])
    record["custom"] = custom
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    server.shutdown()


if __name__ == "__main__":
    main()
