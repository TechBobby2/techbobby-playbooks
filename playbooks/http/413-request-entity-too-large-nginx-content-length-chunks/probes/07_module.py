"""Record the payloadlimit.py CLI, plan examples and classifications of the measured bodies.

    python3 probes/07_module.py    # writes results/07_module.json
"""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import time

from common import save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
MODULE = SANDBOX / "payloadlimit.py"
MIB = 1024 * 1024
if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))

import payloadlimit as pl  # noqa: E402


def run(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, str(MODULE), *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=30)
    return {"exit": done.returncode, "stdout": done.stdout.strip(), "stderr": done.stderr.strip()}


def scenario(plan: dict, size_bytes: int) -> dict:
    hit = pl.first_to_reject(plan, size_bytes)
    return {"size_bytes": size_bytes, "layer": hit["layer"], "limit_bytes": hit["limit_bytes"],
            "accepted": hit["accepted"]}


def main() -> None:
    load = lambda name: json.loads((ROOT / "results" / name).read_text(encoding="utf-8"))
    nginx = load("02_nginx.json")
    aiohttp = load("03_aiohttp.json")
    backends = load("04_backends.json")
    post = load("16_post.json")
    plain = run([])
    json_run = run(["--json", "--nginx", "25m", "--aiohttp", "1048576", "--cloudflare", "free",
                    "--size", "30m"])
    classify_run = run(["--status", "413", "--body",
                        "Maximum request body size 1048576 exceeded.", "--json"])
    plan_plain = run(["--nginx", "25m", "--aiohttp", "1048576", "--cloudflare", "free",
                      "--size", "30m"])
    plans = {
        "default_no_cdn": pl.layer_plan("1m", 1048576, None),
        "nginx25_aio1_free": pl.layer_plan("25m", 1048576, "free"),
        "nginx200_aio200_free": pl.layer_plan("200m", 200 * MIB, "free"),
        "nginx2_aio0_pro": pl.layer_plan("2m", 0, "pro"),
        "all_off": pl.layer_plan(0, 0, None),
    }
    plan_labels = [
        ("default 1m + aiohttp 1 MiB", "default_no_cdn"),
        ("nginx 25m + aiohttp 1 MiB + Cloudflare free", "nginx25_aio1_free"),
        ("nginx 200m + aiohttp 200 MiB + Cloudflare free", "nginx200_aio200_free"),
        ("nginx 2m + aiohttp 0 + Cloudflare pro", "nginx2_aio0_pro"),
        ("all off", "all_off"),
    ]
    plan_block = "\n".join(f"{label}: {pl.format_plan(plans[key])}"
                           for label, key in plan_labels)
    sizes = {
        "default_no_cdn_2m": scenario(plans["default_no_cdn"], 2 * MIB),
        "nginx25_aio1_free_1m": scenario(plans["nginx25_aio1_free"], 1 * MIB),
        "nginx25_aio1_free_2m": scenario(plans["nginx25_aio1_free"], 2 * MIB),
        "nginx25_aio1_free_30m": scenario(plans["nginx25_aio1_free"], 30 * MIB),
        "nginx25_aio1_free_150m": scenario(plans["nginx25_aio1_free"], 150 * MIB),
        "nginx2_aio0_pro_3m": scenario(plans["nginx2_aio0_pro"], 3 * MIB),
    }
    measured = {
        "nginx_html": pl.explain(nginx["cells"]["cl_1m_plus1_default"]["status"],
                                 nginx["cells"]["cl_1m_plus1_default"]["body"],
                                 "nginx/1.26.3"),
        "nginx_json": pl.explain(nginx["cells"]["error_page_json"]["status"],
                                 nginx["cells"]["error_page_json"]["body"],
                                 "nginx/1.26.3"),
        "aiohttp_body": pl.explain(aiohttp["cells"]["cl_1m_plus1_default"]["status"],
                                   aiohttp["cells"]["cl_1m_plus1_default"]["body"], ""),
        "aiohttp_post_body": pl.explain(post["cells"]["post_mp_text_1m_plus1"]["status"],
                                        post["cells"]["post_mp_text_1m_plus1"]["body"], ""),
        "starlette_part": pl.explain(backends["cells"]["fastapi_multipart_text_1m_plus1"]["status"],
                                     backends["cells"]["fastapi_multipart_text_1m_plus1"]["body"],
                                     ""),
        "accepted": pl.explain(200, "{\"received\": 1048576}", ""),
    }
    # 413 bodies the measured patterns do not name: a custom error_page with and without the
    # nginx Server header, a recorded nginx page without the header, and one synthetic
    # custom text page (not a server response) for the no-nginx-token case.
    fallback_inputs = {
        "error_page_json_with_server": (nginx["cells"]["error_page_json"]["body"],
                                        "nginx/1.26.3"),
        "error_page_json_without_server": (nginx["cells"]["error_page_json"]["body"], ""),
        "nginx_html_without_server": (nginx["cells"]["cl_1m_plus1_default"]["body"], ""),
        "custom_page_without_server": (
            "<html><body><h1>413 Payload Too Large</h1>"
            "<p>Request body exceeds the 25 MB upload limit.</p></body></html>", ""),
    }
    fallbacks = {name: pl.explain(413, body, server)
                 for name, (body, server) in fallback_inputs.items()}
    original_patterns = pl.PATTERNS
    try:
        pl.PATTERNS = original_patterns + (("custom-error-page", re.compile(
            r'"error":"payload_too_large","limit_bytes":(\d+)')),)
        after_kind = pl.classify(
            413, fallback_inputs["error_page_json_without_server"][0], "")
    finally:
        pl.PATTERNS = original_patterns
    fallbacks["error_page_json_after_pattern"] = {"kind": after_kind}
    payload = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "plain": plain["stdout"], "plain_exit": plain["exit"],
        "json": json_run["stdout"], "json_exit": json_run["exit"],
        "classify_json": classify_run["stdout"], "classify_exit": classify_run["exit"],
        "plan_plain": plan_plain["stdout"],
        "plan_block": plan_block,
        "plan_texts": {name: pl.format_plan(plan) for name, plan in plans.items()},
        "plans": plans, "sizes": sizes, "measured": measured, "fallbacks": fallbacks,
        "constants": {
            "nginx_default": pl.NGINX_DEFAULT,
            "aiohttp_default": pl.AIOHTTP_DEFAULT,
            "starlette_max_part": pl.STARLETTE_MAX_PART,
            "starlette_spool": pl.STARLETTE_SPOOL,
            "cloudflare_free": pl.CLOUDFLARE_PLANS["free"],
            "cloudflare_pro": pl.CLOUDFLARE_PLANS["pro"],
            "cloudflare_business": pl.CLOUDFLARE_PLANS["business"],
            "cloudflare_enterprise": pl.CLOUDFLARE_PLANS["enterprise"],
            "parse_25m": pl.parse_size("25m"),
            "nginx_limit_from_config": pl.nginx_limit(
                "client_max_body_size 2m;\nserver { client_max_body_size 25M; }"),
            "nginx_limit_default": pl.nginx_limit("server { listen 80; }"),
        },
    }
    save("07_module.json", payload)
    print(plain["stdout"])
    print("---")
    print(plan_plain["stdout"])
    print("---plans---")
    print(plan_block)
    print("---sizes---")
    for name, row in sizes.items():
        print(name, row)
    print("---measured---")
    for name, row in measured.items():
        print(name, row["kind"], row["limit_bytes"])
    print("constants", payload["constants"])


if __name__ == "__main__":
    main()
