"""One HTTP request through one client, printed as JSON. Run as a fresh child process.

    python3 client_child.py client=requests mode=request url=http://127.0.0.1:1/x proxy=http://127.0.0.1:2
    python3 client_child.py client=httpx mode=env url=http://127.0.0.1:1/x
    python3 client_child.py client=urllib mode=handler url=http://... proxy=http://user:p%40ss@...
"""
from __future__ import annotations

import json
import ssl
import subprocess
import sys
import warnings

warnings.simplefilter("ignore")


def parse_args(argv: list[str]) -> dict:
    out = {}
    for item in argv:
        key, _, value = item.partition("=")
        out[key] = value
    return out


def chain(exc: BaseException) -> list[str]:
    parts = []
    current: BaseException | None = exc
    seen = 0
    while current is not None and seen < 4:
        text = f"{type(current).__name__}: {current}"
        text = text.replace("\n", " ")
        parts.append(text[:180])
        current = current.__cause__ or current.__context__
        seen += 1
    return parts


def run_requests(args: dict) -> dict:
    import requests
    url, mode = args["url"], args["mode"]
    try:
        if mode == "request":
            scheme = url.split(":", 1)[0]
            response = requests.get(url, proxies={scheme: args["proxy"]}, timeout=5, verify=False)
            return {"outcome": "status", "status": response.status_code,
                    "body": response.text.strip()[:40]}
        if mode == "session_env":
            session = requests.Session()
            session.proxies = {"http": args["proxy"]}
            response = session.get(url, timeout=5, verify=False)
            return {"outcome": "status", "status": response.status_code,
                    "body": response.text.strip()[:40]}
        response = requests.get(url, timeout=5, verify=False)
        return {"outcome": "status", "status": response.status_code,
                "body": response.text.strip()[:40]}
    except Exception as exc:                                               # noqa: BLE001
        parts = chain(exc)
        return {"outcome": "exception", "exc_type": type(exc).__name__,
                "exc_msg": str(exc).replace("\n", " ")[:300], "chain": parts}


def run_httpx(args: dict) -> dict:
    import httpx
    url, mode = args["url"], args["mode"]
    try:
        if mode == "request":
            with httpx.Client(proxy=args["proxy"], verify=False, timeout=5) as client:
                response = client.get(url)
        else:
            with httpx.Client(verify=False, timeout=5) as client:
                response = client.get(url)
        return {"outcome": "status", "status": response.status_code,
                "body": response.text.strip()[:40]}
    except Exception as exc:                                               # noqa: BLE001
        parts = chain(exc)
        return {"outcome": "exception", "exc_type": type(exc).__name__,
                "exc_msg": str(exc).replace("\n", " ")[:300], "chain": parts}


def run_urllib(args: dict) -> dict:
    import urllib.error
    import urllib.request
    url, mode = args["url"], args["mode"]
    context = ssl._create_unverified_context()
    if mode == "handler":
        proxy = args["proxy"]
        password_mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        password_mgr.add_password(None, proxy.rsplit("@", 1)[-1], "user", "p@ss")
        scheme = url.split(":", 1)[0]
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({scheme: proxy.rsplit("@", 1)[-1]}),
            urllib.request.ProxyBasicAuthHandler(password_mgr),
            urllib.request.HTTPSHandler(context=context))
    elif mode == "request":
        scheme = url.split(":", 1)[0]
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({scheme: args["proxy"]}),
            urllib.request.HTTPSHandler(context=context))
    else:
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(url, timeout=5) as response:
            body = response.read().decode("utf-8", "replace").strip()[:40]
            return {"outcome": "status", "status": response.status, "body": body}
    except urllib.error.HTTPError as exc:
        return {"outcome": "http_error", "status": exc.code, "exc_type": "HTTPError",
                "exc_msg": f"HTTP Error {exc.code}: {exc.reason}"}
    except Exception as exc:                                               # noqa: BLE001
        parts = chain(exc)
        return {"outcome": "exception", "exc_type": type(exc).__name__,
                "exc_msg": str(exc).replace("\n", " ")[:300], "chain": parts}


def run_aiohttp(args: dict) -> dict:
    import asyncio
    import aiohttp
    url, mode = args["url"], args["mode"]

    async def once() -> dict:
        try:
            if mode == "request":
                async with aiohttp.ClientSession(trust_env=False) as session:
                    async with session.get(url, proxy=args["proxy"], ssl=False,
                                           timeout=aiohttp.ClientTimeout(total=5)) as response:
                        body = (await response.text()).strip()[:40]
                        return {"outcome": "status", "status": response.status, "body": body}
            async with aiohttp.ClientSession(trust_env=(mode == "env_trust")) as session:
                async with session.get(url, ssl=False,
                                       timeout=aiohttp.ClientTimeout(total=5)) as response:
                    body = (await response.text()).strip()[:40]
                    return {"outcome": "status", "status": response.status, "body": body}
        except Exception as exc:                                           # noqa: BLE001
            parts = chain(exc)
            return {"outcome": "exception", "exc_type": type(exc).__name__,
                    "exc_msg": str(exc).replace("\n", " ")[:300], "chain": parts}

    return asyncio.run(once())


def run_curl(args: dict) -> dict:
    url, mode = args["url"], args["mode"]
    command = ["curl", "-sS", "-k", "--max-time", "8", "-w", "\nHTTP_CODE=%{http_code}"]
    if mode == "request":
        command += ["-x", args["proxy"]]
    command.append(url)
    done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    out = done.stdout
    code = ""
    if "\nHTTP_CODE=" in out:
        out, _, code = out.rpartition("\nHTTP_CODE=")
    stderr_lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    if done.returncode == 0 and code:
        return {"outcome": "status", "status": int(code), "body": out.strip()[:40]}
    return {"outcome": "exit", "rc": done.returncode,
            "stderr_last": stderr_lines[-1] if stderr_lines else "",
            "body": out.strip()[:40]}


RUNNERS = {"requests": run_requests, "httpx": run_httpx, "urllib": run_urllib,
           "aiohttp": run_aiohttp, "curl": run_curl}


def main() -> None:
    args = parse_args(sys.argv[1:])
    result = RUNNERS[args["client"]](args)
    result["client"] = args["client"]
    result["mode"] = args["mode"]
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
