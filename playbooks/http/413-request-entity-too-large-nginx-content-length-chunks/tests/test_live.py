"""A live re-run of the aiohttp and nginx boundaries in fresh processes."""
from __future__ import annotations

import http.client
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

import pytest

import payloadlimit as pl

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
PROBES = ROOT / "probes"
if str(PROBES) not in sys.path:
    sys.path.insert(0, str(PROBES))

from common import Backend, Nginx, free_port  # noqa: E402


def post(port: int, size: int) -> tuple[int, str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    conn.request("POST", "/upload", body=b"x" * size)
    response = conn.getresponse()
    body = response.read().decode("utf-8", "replace")
    conn.close()
    return response.status, body


def test_payloadlimit_live():
    plan = pl.layer_plan("25m", 1048576, "free")
    assert plan["lowest_limit"] == "aiohttp" and plan["lowest_limit_bytes"] == 1048576
    assert pl.first_to_reject(plan, 30 * 1024 * 1024)["layer"] == "nginx"
    assert pl.first_to_reject(plan, 150 * 1024 * 1024)["layer"] == "cloudflare"
    assert pl.classify(413, "Maximum request body size 1048576 exceeded.") == "aiohttp-body"
    assert pl.classify(413, "<html><title>413 Request Entity Too Large</title></html>",
                       "nginx/1.26.3") == "nginx-413"
    assert pl.explain(400, '{"detail":"Field exceeded maximum size of 1024KB."}')["limit_bytes"] == 1048576


def test_quickfix_snippets_run_as_scripts():
    before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                            text=True, timeout=60, cwd=SANDBOX)
    assert before.returncode == 0 and before.stderr == ""
    assert before.stdout.strip() == (
        "413 Request Entity Too Large Maximum request body size 1024 exceeded.")
    after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                           text=True, timeout=60, cwd=SANDBOX)
    assert after.returncode == 0 and after.stderr == ""
    assert after.stdout.strip() == '200 OK {"bytes": 1500}'


def test_aiohttp_default_limit_live():
    port = free_port()
    proc = subprocess.Popen([sys.executable, str(PROBES / "aiohttp_app.py"), str(port),
                             "1048576", "read"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 8
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health",
                                            timeout=0.5) as response:
                    if response.status == 200:
                        break
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        else:
            raise AssertionError("aiohttp server did not start")
        status, body = post(port, 1048576)
        assert status == 200, body
        status, body = post(port, 1048577)
        assert status == 413
        assert body == "Maximum request body size 1048576 exceeded."
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_nginx_default_limit_live():
    from common import NGINX_BIN
    if not NGINX_BIN.exists():
        pytest.skip("nginx test binary is not present on this machine")
    with Backend() as backend, Nginx(backend.port) as nginx:
        status, body = post(nginx.port, 1048576)
        assert status == 200, body
        assert json.loads(body)["received"] == 1048576
        status, body = post(nginx.port, 1048577)
        assert status == 413
        assert "413 Request Entity Too Large" in body
