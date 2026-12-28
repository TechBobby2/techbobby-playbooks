#!/usr/bin/env python3
"""The exact error each client raises when the chain passes its cap (5 runs each)."""
from __future__ import annotations

import asyncio
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_messages.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

RUNS = 5


def norm(text: str, port: int) -> str:
    return text.replace(str(port), "<port>")


def urllib_error(port: int) -> dict:
    import urllib.error
    import urllib.request

    url = f"http://127.0.0.1:{port}/hop/11"
    try:
        urllib.request.urlopen(url, timeout=15)
    except urllib.error.HTTPError as exc:
        reason = norm(str(exc.reason), port)
        return {"module": type(exc).__module__, "qualname": type(exc).__qualname__,
                "name": type(exc).__name__, "str": norm(str(exc), port),
                "str_len": len(norm(str(exc), port)),
                "code": exc.code, "reason": reason, "reason_len": len(reason),
                "reason_lines": len(reason.splitlines()),
                "args_len": len(exc.args),
                "mro": [c.__name__ for c in type(exc).__mro__[:4]],
                "location": exc.headers.get("Location") if exc.headers else None}
    raise SystemExit("urllib did not fail")


def requests_error(port: int) -> dict:
    import requests

    url = f"http://127.0.0.1:{port}/hop/31"
    try:
        requests.get(url, timeout=15)
    except Exception as exc:  # noqa: BLE001
        message = norm(str(exc), port)
        return {"module": type(exc).__module__, "qualname": type(exc).__qualname__,
                "name": type(exc).__name__, "str": message, "str_len": len(message),
                "args_len": len(exc.args), "args": [norm(str(a), port) for a in exc.args],
                "mro": [c.__name__ for c in type(exc).__mro__[:4]],
                "response_status": getattr(getattr(exc, "response", None), "status_code", None),
                "history_len": len(getattr(getattr(exc, "response", None), "history", []) or [])}
    raise SystemExit("requests did not fail")


def httpx_error(port: int) -> dict:
    import httpx

    url = f"http://127.0.0.1:{port}/hop/21"
    try:
        with httpx.Client(follow_redirects=True, timeout=15) as client:
            client.get(url)
    except Exception as exc:  # noqa: BLE001
        message = norm(str(exc), port)
        return {"module": type(exc).__module__, "qualname": type(exc).__qualname__,
                "name": type(exc).__name__, "str": message, "str_len": len(message),
                "args_len": len(exc.args), "args": [norm(str(a), port) for a in exc.args],
                "mro": [c.__name__ for c in type(exc).__mro__[:4]],
                "request_url": norm(str(getattr(getattr(exc, "request", None), "url", "")), port)}
    raise SystemExit("httpx did not fail")


def aiohttp_error(port: int) -> dict:
    import aiohttp

    url = f"http://127.0.0.1:{port}/hop/10"

    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                await response.text()

    try:
        asyncio.run(go())
    except Exception as exc:  # noqa: BLE001
        message = norm(str(exc), port)
        return {"module": type(exc).__module__, "qualname": type(exc).__qualname__,
                "name": type(exc).__name__, "str": message, "str_len": len(message),
                "args_len": len(exc.args), "args": [norm(str(a), port) for a in exc.args],
                "mro": [c.__name__ for c in type(exc).__mro__[:4]],
                "status": getattr(exc, "status", None),
                "message_attr": getattr(exc, "message", None),
                "url": norm(str(getattr(exc, "url", "")), port)}
    raise SystemExit("aiohttp did not fail")


def curl_error(port: int) -> dict:
    url = f"http://127.0.0.1:{port}/hop/51"
    done = subprocess.run(["curl", "-sS", "-L", "-o", "/dev/null",
                           "-w", "%{http_code} %{num_redirects}", url],
                          capture_output=True, text=True, timeout=30)
    return {"returncode": done.returncode, "stdout": done.stdout.strip(),
            "stderr": norm(done.stderr.strip(), port),
            "stderr_len": len(done.stderr.strip()),
            "stderr_lines": len(done.stderr.strip().splitlines())}


def chromium_error(port: int) -> dict:
    from playwright.sync_api import sync_playwright

    url = f"http://127.0.0.1:{port}/hop/20"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        page = context.new_page()
        try:
            page.goto(url, wait_until="load", timeout=20000)
        except Exception as exc:  # noqa: BLE001
            first = str(exc).splitlines()[0]
            match = re.search(r"(net::ERR_[A-Z_]+)", first)
            out = {"name": match.group(1) if match else "Error", "first_line": norm(first, port)[:200],
                   "after_url": page.url}
        else:
            raise SystemExit("chromium did not fail")
        finally:
            context.close()
            browser.close()
    return out


def main() -> None:
    server, port = lab.serve("A")
    clients = {"urllib": urllib_error, "requests": requests_error, "httpx": httpx_error,
               "aiohttp": aiohttp_error, "curl": curl_error, "chromium": chromium_error}
    record = {"meta": {"runs_each": RUNS}, "errors": {}}
    for name, fn in clients.items():
        runs = [fn(port) for _ in range(RUNS)]
        keys = [json.dumps(run, sort_keys=True) for run in runs]
        first = runs[0]
        first["identical_runs"] = keys.count(keys[0])
        record["errors"][name] = first
        print(name, first.get("name") or first.get("returncode"),
              first.get("str") or first.get("stderr") or first.get("first_line"),
              f"identical={first['identical_runs']}/5")
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    server.shutdown()


if __name__ == "__main__":
    main()
