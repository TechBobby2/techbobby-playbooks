"""Tests that read the two extra records: the br/zstd probe and the nginx probe."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

CLIENTS = ("requests", "urllib3", "httpx", "aiohttp", "urllib", "curl")

# client -> (code, body_len) per codec cell with the decoder packages installed.
CODEC_EXPECTED = {
    "br_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145),
              "aiohttp": ("decoded", 145), "urllib": ("raw", 102), "curl": ("decoded", 145)},
    "br_half": {"requests": ("partial", 18), "urllib3": ("partial", 18), "httpx": ("partial", 18),
                "aiohttp": ("partial", 18), "urllib": ("raw", 51), "curl": ("partial", 18)},
    "br_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0),
                 "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "zstd_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145),
                "aiohttp": ("decoded", 145), "urllib": ("raw", 135), "curl": ("decoded", 145)},
    "zstd_half": {"requests": ("empty", 0), "urllib3": ("error", 0), "httpx": ("error", 0),
                  "aiohttp": ("empty", 0), "urllib": ("raw", 67), "curl": ("empty", 0)},
    "zstd_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0),
                   "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
}

NGINX_EXPECTED = {
    "plain_identity": {"requests": ("decoded", 145), "urllib3": ("unchanged", 145),
                       "httpx": ("decoded", 145), "aiohttp": ("decoded", 145),
                       "urllib": ("unchanged", 145), "curl": ("decoded", 145)},
    "gzip_valid": {"requests": ("decoded", 145), "urllib3": ("decoded", 145),
                   "httpx": ("decoded", 145), "aiohttp": ("decoded", 145),
                   "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "gzip_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0),
                   "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "gzip_no_ce": {"requests": ("gzip_left", 142), "urllib3": ("raw", 142),
                   "httpx": ("gzip_left", 142), "aiohttp": ("gzip_left", 142),
                   "urllib": ("raw", 142), "curl": ("gzip_left", 142)},
    "gzip_trunc_half": {"requests": ("partial", 40), "urllib3": ("partial", 40),
                        "httpx": ("partial", 40), "aiohttp": ("partial", 40),
                        "urllib": ("raw", 71), "curl": ("partial", 40)},
}


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_codec_probe_meta_and_stability():
    data = load("07_codecs.json")
    meta = data["meta"]
    assert meta["cells"] == 6 and meta["runs_each"] == 7
    assert meta["client_cells"] == 36 and meta["runs_total"] == 252
    assert meta["packages"] == {"brotli": "1.2.1", "zstandard": "0.26.0",
                                "backports.zstd": "1.9.0"}
    assert data["summary"] == {"identical_client_cells": 36, "client_cells": 36}
    for name, cell in data["cells"].items():
        for client, outcome in cell["outcomes"].items():
            assert outcome["identical_runs"] is True, (name, client)
            assert len(outcome["runs"]) == 7, (name, client)


def test_codec_cells_recorded_outcome():
    data = load("07_codecs.json")
    assert set(data["cells"]) == set(CODEC_EXPECTED)
    for name, expected in CODEC_EXPECTED.items():
        for client, (code, body_len) in expected.items():
            got = data["cells"][name]["outcomes"][client]
            assert (got["code"], got["body_len"]) == (code, body_len), (name, client)
    outcomes = data["cells"]["zstd_half"]["outcomes"]
    assert "incomplete" in outcomes["urllib3"]["error_message"].lower()
    assert "incomplete" in outcomes["httpx"]["error_message"].lower()
    assert "brotli" in data["cells"]["br_plain"]["outcomes"]["httpx"]["error_message"].lower()
    advertised = data["accept_encoding"]
    for client in ("requests", "httpx", "aiohttp"):
        assert next(iter(advertised[client]["values"])) == "gzip, deflate, br, zstd"
    assert next(iter(advertised["urllib3"]["values"])) == "identity"
    assert next(iter(advertised["urllib"]["values"])) == "identity"
    assert next(iter(advertised["curl"]["values"])) == "deflate, gzip, br, zstd"


def test_nginx_probe_meta_and_stability():
    data = load("08_nginx.json")
    meta = data["meta"]
    assert meta["nginx_version"] == "nginx version: nginx/1.26.3"
    assert meta["cells"] == 5 and meta["runs_each"] == 7
    assert meta["client_cells"] == 30 and meta["runs_total"] == 210
    assert data["summary"] == {"identical_client_cells": 30, "client_cells": 30}
    for name, cell in data["cells"].items():
        for client, outcome in cell["outcomes"].items():
            assert outcome["identical_runs"] is True, (name, client)


def test_nginx_cells_recorded_outcome():
    data = load("08_nginx.json")
    assert set(data["cells"]) == set(NGINX_EXPECTED)
    for name, expected in NGINX_EXPECTED.items():
        for client, (code, body_len) in expected.items():
            got = data["cells"][name]["outcomes"][client]
            assert (got["code"], got["body_len"]) == (code, body_len), (name, client)


def test_nginx_headers_written_per_client():
    data = load("08_nginx.json")
    headers = data["observed_headers"]
    plain = headers["plain_identity"]
    assert plain["requests"]["content_encoding"] == "gzip"
    assert plain["requests"]["transfer_encoding"] == "chunked"
    assert plain["requests"]["body_bytes"] == 142
    assert plain["urllib3"]["content_encoding"] is None
    assert plain["urllib3"]["content_length"] == "145"
    assert plain["urllib3"]["body_bytes"] == 145
    no_ce = headers["gzip_no_ce"]
    assert no_ce["requests"]["content_encoding"] == "gzip"
    assert no_ce["requests"]["transfer_encoding"] == "chunked"
    assert no_ce["requests"]["body_bytes"] == 165
    assert no_ce["urllib3"]["content_encoding"] is None and no_ce["urllib3"]["body_bytes"] == 142
    for client in ("requests", "urllib3", "httpx", "aiohttp", "urllib", "curl"):
        assert headers["gzip_plain"][client]["content_encoding"] == "gzip"
        assert headers["gzip_plain"][client]["content_length"] == "145"
        assert headers["gzip_valid"][client]["content_length"] == "142"
        assert headers["gzip_trunc_half"][client]["content_length"] == "71"
        assert headers["gzip_plain"][client]["transfer_encoding"] is None
