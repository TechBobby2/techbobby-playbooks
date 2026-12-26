"""payloadlimit.py: sizes, layer plans, classifiers and the CLI."""
from __future__ import annotations

import json
import subprocess
import sys
import pathlib

import payloadlimit as pl

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
MODULE = SANDBOX / "payloadlimit.py"


def test_defaults_match_the_measured_servers():
    assert pl.NGINX_DEFAULT == 1024 * 1024
    assert pl.AIOHTTP_DEFAULT == 1024 * 1024
    assert pl.STARLETTE_MAX_PART == 1024 * 1024
    assert pl.STARLETTE_SPOOL == 1024 * 1024
    assert pl.CLOUDFLARE_PLANS == {
        "free": 100 * 1024 * 1024, "pro": 100 * 1024 * 1024,
        "business": 200 * 1024 * 1024, "enterprise": 5000 * 1024 * 1024}


def test_parse_size_and_nginx_limit():
    assert pl.parse_size("1m") == 1048576
    assert pl.parse_size("2M") == 2097152
    assert pl.parse_size("25m") == 26214400
    assert pl.parse_size("1k") == 1024
    assert pl.parse_size("0") == 0
    assert pl.parse_size(1048576) == 1048576
    assert pl.nginx_limit("server { listen 80; }") == 1048576
    config = "client_max_body_size 2m;\nlocation /upload/ { client_max_body_size 25m; }"
    assert pl.nginx_limit(config) == 26214400
    try:
        pl.parse_size("ten megabytes")
    except ValueError:
        pass
    else:
        raise AssertionError("parse_size accepted a non-size")
    # a text scan: the last match wins wherever it sits, and a commented line still matches
    assert pl.nginx_limit("location /upload/ { client_max_body_size 25m; }\n"
                          "server { client_max_body_size 1m; }") == 1048576
    assert pl.nginx_limit("# client_max_body_size 2m;\nserver { }") == 2097152


def test_layer_plan_names_the_lowest_limit_and_first_to_reject():
    plan = pl.layer_plan("1m", 1048576, None)
    assert plan["lowest_limit"] == "nginx" and plan["lowest_limit_bytes"] == 1048576
    assert "header-time" in plan["lowest_limit_when"]
    assert [item["layer"] for item in plan["layers"]] == ["nginx", "aiohttp"]
    half = pl.layer_plan("25m", 1048576, "free")
    assert half["lowest_limit"] == "aiohttp" and half["lowest_limit_bytes"] == 1048576
    assert "read-time" in half["lowest_limit_when"]
    assert [item["layer"] for item in half["layers"]] == ["cloudflare", "nginx", "aiohttp"]
    # request order, not limit order: a 30 MiB body meets nginx at 25m first, 150 MiB meets
    # the Cloudflare edge first, and 2 MiB passes nginx and stops at aiohttp.
    assert pl.first_to_reject(half, 30 * 1024 * 1024)["layer"] == "nginx"
    assert pl.first_to_reject(half, 150 * 1024 * 1024)["layer"] == "cloudflare"
    assert pl.first_to_reject(half, 2 * 1024 * 1024)["layer"] == "aiohttp"
    assert pl.first_to_reject(half, 1024 * 1024)["accepted"] is True
    both = pl.layer_plan("200m", 200 * 1024 * 1024, "free")
    assert both["lowest_limit"] == "cloudflare" and both["lowest_limit_bytes"] == 100 * 1024 * 1024
    assert pl.first_to_reject(both, 150 * 1024 * 1024)["layer"] == "cloudflare"
    disabled = pl.layer_plan("2m", 0, "pro")
    assert disabled["lowest_limit"] == "nginx" and len(disabled["layers"]) == 2
    assert pl.first_to_reject(disabled, 3 * 1024 * 1024)["layer"] == "nginx"
    off = pl.layer_plan(0, 0, None)
    assert off["unlimited"] is True and off["lowest_limit"] is None
    assert pl.format_plan(off) == "layers: none configured; no body limit in this stack"
    assert "lowest limit: aiohttp at 1 MiB" in pl.format_plan(half)
    assert "30 MiB: nginx rejects first at 25 MiB" in pl.format_plan(half, 30 * 1024 * 1024)


def test_classify_measured_responses():
    nginx_html = ("<html><head><title>413 Request Entity Too Large</title></head>"
                  "<body><center><h1>413 Request Entity Too Large</h1></center>"
                  "<hr><center>nginx/1.26.3</center></body></html>")
    assert pl.classify(413, nginx_html, "nginx/1.26.3") == "nginx-413"
    assert pl.classify(413, "Maximum request body size 1048576 exceeded.") == "aiohttp-body"
    assert pl.classify(413, "Maximum request body size 1024 exceeded.") == "aiohttp-body"
    assert pl.classify(400, '{"detail":"Part exceeded maximum size of 1024KB."}') == "starlette-part"
    assert pl.classify(400, '{"detail":"Field exceeded maximum size of 1024KB."}') == "starlette-field"
    assert pl.classify(413, "client intended to send too large body: 1048577 bytes") == "nginx-body-log"
    assert pl.classify(413, "client intended to send too large chunked body: 1048576+65536 bytes") \
        == "nginx-chunked-log"
    assert pl.classify(413, "<html>custom</html>") == "generic-413"
    assert pl.classify(200, '{"received": 1}') == "accepted"
    assert pl.classify(500, "oops") == "other"


def test_limit_from_body_and_explain():
    assert pl.limit_from_body("Maximum request body size 1048576 exceeded.") == 1048576
    assert pl.limit_from_body("Maximum request body size 1024 exceeded.") == 1024
    assert pl.limit_from_body('{"detail":"Part exceeded maximum size of 1024KB."}') == 1048576
    assert pl.limit_from_body("client intended to send too large chunked body: 1048576+65536 bytes") \
        == 1114112
    assert pl.limit_from_body("413 Request Entity Too Large") is None
    out = pl.explain(413, "Maximum request body size 1048576 exceeded.")
    assert out["kind"] == "aiohttp-body" and out["limit_bytes"] == 1048576
    assert "client_max_size" in out["next"]
    nginx = pl.explain(413, "<h1>413 Request Entity Too Large</h1>", "nginx/1.26.3")
    assert nginx["kind"] == "nginx-413" and nginx["limit_bytes"] is None
    assert "client_max_body_size" in nginx["next"]
    assert pl.format_size(1048576) == "1 MiB"
    assert pl.format_size(1024) == "1 KiB"
    assert pl.format_size(None) == "unknown"


def test_cli_plain_json_and_classify():
    plain = subprocess.run([sys.executable, str(MODULE)], cwd=SANDBOX,
                           capture_output=True, text=True, timeout=30)
    assert plain.returncode == 0
    lines = plain.stdout.strip().splitlines()
    assert lines[0].startswith("layers: nginx=1 MiB, aiohttp=1 MiB -> lowest limit: nginx at 1 MiB")
    assert "aiohttp-body: limit 1 MiB" in plain.stdout
    assert "starlette-part: limit 1 MiB" in plain.stdout
    plan = subprocess.run([sys.executable, str(MODULE), "--json", "--nginx", "25m",
                           "--aiohttp", "1048576", "--cloudflare", "free", "--size", "30m"],
                          cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    data = json.loads(plan.stdout)
    assert data["lowest_limit"] == "aiohttp" and data["lowest_limit_bytes"] == 1048576
    assert data["first_for_size"]["layer"] == "nginx"
    assert data["size_bytes"] == 30 * 1024 * 1024
    one = subprocess.run([sys.executable, str(MODULE), "--status", "413", "--body",
                          "Maximum request body size 1048576 exceeded.", "--json"],
                         cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    result = json.loads(one.stdout)
    assert result["kind"] == "aiohttp-body" and result["limit_bytes"] == 1048576
