"""Tests that read the recorded JSON: the matrix, the streaming probe and the host facts."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

# What each client returned in its seven runs, from results/02_cells.json:
# client -> (code, body_len). Every run of a client-cell must equal its first run.
EXPECTED_CODES = {
    "no_ce": {"requests": ("unchanged", 145), "urllib3": ("unchanged", 145), "httpx": ("unchanged", 145), "aiohttp": ("unchanged", 145), "urllib": ("unchanged", 145), "curl": ("unchanged", 145)},
    "identity": {"requests": ("unchanged", 145), "urllib3": ("unchanged", 145), "httpx": ("unchanged", 145), "aiohttp": ("unchanged", 145), "urllib": ("unchanged", 145), "curl": ("unchanged", 145)},
    "gzip_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "deflate_zlib_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 130), "curl": ("decoded", 145)},
    "deflate_raw_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 124), "curl": ("decoded", 145)},
    "gzip_empty": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("empty", 0), "curl": ("empty", 0)},
    "gzip_204": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("empty", 0), "curl": ("empty", 0)},
    "gzip_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "gzip_404_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("error", 0), "curl": ("error", 0)},
    "gzip_magic_only": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("raw", 24), "curl": ("error", 0)},
    "gzip_crc": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("raw", 142), "curl": ("error", 0)},
    "deflate_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "gzip_trunc_half": {"requests": ("partial", 40), "urllib3": ("partial", 40), "httpx": ("partial", 40), "aiohttp": ("partial", 40), "urllib": ("raw", 71), "curl": ("partial", 40)},
    "gzip_trunc_header": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("raw", 10), "curl": ("empty", 0)},
    "gzip_trunc_trailer": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 138), "curl": ("decoded", 145)},
    "gzip_trunc_trailer8": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 134), "curl": ("decoded", 145)},
    "deflate_trunc_half": {"requests": ("partial", 43), "urllib3": ("partial", 43), "httpx": ("partial", 43), "aiohttp": ("error", 0), "urllib": ("raw", 65), "curl": ("partial", 43)},
    "gzip_double_once": {"requests": ("gzip_left", 142), "urllib3": ("gzip_left", 142), "httpx": ("gzip_left", 142), "aiohttp": ("gzip_left", 142), "urllib": ("raw", 165), "curl": ("gzip_left", 142)},
    "gzip_double_list": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("raw", 165), "urllib": ("raw", 165), "curl": ("decoded", 145)},
    "gzip_multi_member": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("partial", 20), "aiohttp": ("decoded", 145), "urllib": ("raw", 170), "curl": ("error", 0)},
    "gzip_trailing": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("error", 0), "urllib": ("raw", 150), "curl": ("error", 0)},
    "xgzip": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("raw", 142), "aiohttp": ("raw", 142), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "gzip_upper": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "gzip_identity_list": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("decoded", 145), "aiohttp": ("raw", 142), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "br_plain": {"requests": ("unchanged", 145), "urllib3": ("unchanged", 145), "httpx": ("unchanged", 145), "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "zstd_plain": {"requests": ("unchanged", 145), "urllib3": ("unchanged", 145), "httpx": ("unchanged", 145), "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "unknown_encoding": {"requests": ("unchanged", 145), "urllib3": ("unchanged", 145), "httpx": ("unchanged", 145), "aiohttp": ("unchanged", 145), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "chunked_gzip_ok": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "chunked_gzip_plain": {"requests": ("error", 0), "urllib3": ("error", 0), "httpx": ("error", 0), "aiohttp": ("error", 0), "urllib": ("unchanged", 145), "curl": ("error", 0)},
    "chunked_gzip_trunc_half": {"requests": ("partial", 40), "urllib3": ("partial", 40), "httpx": ("partial", 40), "aiohttp": ("partial", 40), "urllib": ("raw", 71), "curl": ("partial", 40)},
    "gzip_close_delimited": {"requests": ("decoded", 145), "urllib3": ("decoded", 145), "httpx": ("decoded", 145), "aiohttp": ("decoded", 145), "urllib": ("raw", 142), "curl": ("decoded", 145)},
    "keepalive_gzip_trunc_half": {"requests": ("partial", 40), "urllib3": ("partial", 40), "httpx": ("partial", 40), "aiohttp": ("partial", 40), "urllib": ("raw", 71), "curl": ("partial", 40)},
    "head_gzip_ok": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("empty", 0), "curl": ("empty", 0)},
    "head_gzip_plain": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("empty", 0), "curl": ("empty", 0)},
    "not_modified_gzip": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("error", 0), "curl": ("empty", 0)},
    "not_modified_plain": {"requests": ("empty", 0), "urllib3": ("empty", 0), "httpx": ("empty", 0), "aiohttp": ("empty", 0), "urllib": ("error", 0), "curl": ("empty", 0)},
}

EXPECTED_ACCEPT = {
    "requests": "gzip, deflate",
    "httpx": "gzip, deflate",
    "aiohttp": "gzip, deflate",
    "urllib3": "identity",
    "urllib": "identity",
    "curl": "deflate, gzip, br, zstd",
}


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_matrix_meta():
    data = load("02_cells.json")
    meta = data["meta"]
    assert meta["clients"] == ["requests", "urllib3", "httpx", "aiohttp", "urllib", "curl"]
    assert meta["cells"] == 36
    assert meta["runs_each"] == 7
    assert meta["client_cells"] == 216
    assert meta["runs_total"] == 1512
    assert meta["payload_len"] == 145
    assert len(data["cells"]) == 36


def test_every_client_cell_is_identical_in_all_seven_runs():
    data = load("02_cells.json")
    assert data["summary"] == {"identical_client_cells": 216, "client_cells": 216}
    for name, cell in data["cells"].items():
        for client, outcome in cell["outcomes"].items():
            assert outcome["identical_runs"] is True, (name, client)
            assert len(outcome["runs"]) == 7, (name, client)
            assert len(set(outcome["codes"])) == 1, (name, client)


def test_every_cell_has_the_recorded_outcome():
    data = load("02_cells.json")
    assert set(data["cells"]) == set(EXPECTED_CODES)
    for name, expected in EXPECTED_CODES.items():
        outcomes = data["cells"][name]["outcomes"]
        for client, (code, body_len) in expected.items():
            got = outcomes[client]
            assert (got["code"], got["body_len"]) == (code, body_len), (name, client, got["code"], got["body_len"])


def test_group_counts():
    data = load("02_cells.json")
    counts: dict[str, int] = {}
    for cell in data["cells"].values():
        counts[cell["group"]] = counts.get(cell["group"], 0) + 1
    assert counts == {"control": 7, "declared": 5, "truncated": 5, "chain": 4, "names": 6,
                      "framing": 5, "status": 4}


def test_framing_and_status_cells_carry_their_wire_attributes():
    data = load("02_cells.json")
    cells = data["cells"]
    assert cells["chunked_gzip_ok"]["framing"] == "chunked" and cells["chunked_gzip_ok"]["chunk"] == 17
    assert cells["gzip_close_delimited"]["framing"] == "close"
    assert cells["keepalive_gzip_trunc_half"]["framing"] == "keepalive"
    assert cells["head_gzip_ok"]["method"] == "HEAD" and cells["head_gzip_ok"]["wire_len"] == 0
    assert cells["head_gzip_ok"]["body_len"] == 142
    assert cells["not_modified_gzip"]["status"] == 304 and cells["not_modified_gzip"]["wire_len"] == 0
    assert cells["not_modified_gzip"]["header"] == "gzip"
    assert cells["not_modified_plain"]["header"] is None
    assert data["cells"]["not_modified_gzip"]["outcomes"]["urllib"]["error_type"] == "HTTPError"


def test_accept_encoding_advertised_by_each_client():
    data = load("02_cells.json")
    advertised = data["accept_encoding"]
    for client, value in EXPECTED_ACCEPT.items():
        assert distinguished(advertised[client]["values"]) == value
        assert advertised[client]["requests"] == 36 * 7
    assert set(advertised) == set(EXPECTED_ACCEPT)


def distinguished(values: dict) -> str:
    assert len(values) == 1, values
    return next(iter(values))


def test_error_shapes_on_gzip_plain():
    data = load("02_cells.json")
    outcomes = data["cells"]["gzip_plain"]["outcomes"]
    assert outcomes["requests"]["error_type"] == "ContentDecodingError"
    assert outcomes["urllib3"]["error_type"] == "DecodeError"
    assert outcomes["httpx"]["error_type"] == "DecodingError"
    assert outcomes["aiohttp"]["error_type"] == "ClientPayloadError"
    assert outcomes["curl"]["error_type"] == "curl exit" and outcomes["curl"]["returncode"] == 61
    assert outcomes["urllib"]["code"] == "unchanged"
    for client in ("requests", "urllib3", "httpx", "curl"):
        assert "incorrect header check" in outcomes[client]["error_message"], client
    assert "Can not decode content-encoding: gzip" in outcomes["aiohttp"]["error_message"]


def test_error_shapes_on_gzip_crc_and_leading_cause():
    data = load("02_cells.json")
    outcomes = data["cells"]["gzip_crc"]["outcomes"]
    for client in ("requests", "urllib3", "httpx", "curl"):
        assert "incorrect data check" in outcomes[client]["error_message"], client
    assert "zlib.error" in outcomes["requests"]["error_chain"]
    assert "urllib3.exceptions.DecodeError" in outcomes["requests"]["error_chain"]
    assert "aiohttp.http_exceptions.ContentEncodingError" in outcomes["aiohttp"]["error_chain"]


def test_curl_exit_codes_elsewhere():
    data = load("02_cells.json")
    assert data["cells"]["gzip_multi_member"]["outcomes"]["curl"]["returncode"] == 23
    assert data["cells"]["gzip_trailing"]["outcomes"]["curl"]["returncode"] == 23
    assert data["cells"]["br_plain"]["outcomes"]["curl"]["returncode"] == 61
    assert data["cells"]["unknown_encoding"]["outcomes"]["curl"]["returncode"] == 61
    assert "Failed writing received data" in data["cells"]["gzip_trailing"]["outcomes"]["curl"]["error_message"]


def test_streaming_probe():
    data = load("04_stream.json")
    assert data["chunk_bytes"] == 16 and data["runs"] == 5
    cells = data["cells"]
    assert cells["gzip_ok"]["requests"]["chunks"] == 10
    assert cells["gzip_ok"]["requests"]["bytes"] == 145
    assert cells["gzip_plain"]["requests"]["chunks"] == 0
    assert cells["gzip_plain"]["requests"]["completed"] is False
    assert cells["gzip_plain"]["httpx"]["chunks"] == 0
    assert cells["gzip_crc"]["requests"]["chunks"] == 9
    assert cells["gzip_crc"]["requests"]["bytes"] == 144
    assert cells["gzip_crc"]["requests"]["completed"] is False
    assert cells["gzip_crc"]["httpx"]["chunks"] == 0
    assert cells["gzip_crc"]["httpx"]["completed"] is False
    assert cells["gzip_trunc_half"]["requests"]["chunks"] == 3
    assert cells["gzip_trunc_half"]["requests"]["bytes"] == 40
    assert cells["gzip_trunc_half"]["requests"]["completed"] is True
    assert cells["gzip_trailing"]["requests"]["completed"] is True
    for name, entry in cells.items():
        for client, row in entry.items():
            assert row["identical_runs"] is True, (name, client)


def test_host_record():
    host = load("01_host.json")
    assert host["kernel"] == "6.12.123-guest-1.2"
    assert host["python"] == "3.12.16"
    assert host["cpus"] == 4
    assert host["clients"]["curl"] == "curl 8.14.1"
    assert host["clients"]["requests"] == "2.34.2"
    assert host["clients"]["urllib3"] == "2.8.0"
    assert host["clients"]["httpx"] == "0.28.1"
    assert host["clients"]["aiohttp"] == "3.14.5"
    assert host["curl_brotli"] is True and host["curl_zstd"] is True
    assert host["python_brotli"] is False and host["python_zstandard"] is False
    assert host["payload_len"] == 145
    assert host["cells"] == 36
    assert host["groups"] == {"control": 7, "declared": 5, "truncated": 5, "chain": 4,
                              "names": 6, "framing": 5, "status": 4}


def test_example_output():
    example = load("06_example.json")["stdout"]
    lines = {
        "plain": "not_compressed",
        "valid": "ok",
        "cut in half": "truncated",
        "gzipped twice": "double_encoded",
        "twice, declared": "ok",
    }
    for name, verdict in lines.items():
        assert f"{name:16} header=" in example and f"-> {verdict}" in example, name
    assert "payload 145 bytes, gzip stream 142 bytes" in example
    assert "['gzip', 'identity']" in example
