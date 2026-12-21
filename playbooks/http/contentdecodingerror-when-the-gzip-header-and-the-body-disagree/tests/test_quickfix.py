"""The quick fix module: strict decode for gzip, x-gzip and deflate, and what it refuses.

sandbox/quickfix.py is the code the page prints below its TL;DR (same lines, copied there
by the builder). These tests run the shipped file on the recorded cells.
"""
from __future__ import annotations

import zlib

import pytest

import cells
import quickfix

SPECS = cells.build()
PAYLOAD = cells.PAYLOAD
decode_strict = quickfix.decode_strict


def test_decodes_the_recorded_streams_to_the_payload():
    for name in ("gzip_ok", "deflate_zlib_ok", "xgzip", "gzip_double_list", "gzip_upper"):
        spec = SPECS[name]
        assert decode_strict(spec["body"], spec["header"]) == PAYLOAD, name
    assert decode_strict(PAYLOAD, None) == PAYLOAD
    assert decode_strict(PAYLOAD, "identity") == PAYLOAD


def test_refuses_a_plain_body_and_every_cut_gzip_stream():
    with pytest.raises(zlib.error):
        decode_strict(SPECS["gzip_plain"]["body"], "gzip")
    for name in ("gzip_trunc_half", "gzip_trunc_header", "gzip_trunc_trailer",
                 "gzip_trunc_trailer8"):
        spec = SPECS[name]
        with pytest.raises(ValueError, match="stream cut before its end marker"):
            decode_strict(spec["body"], spec["header"])


def test_refuses_unknown_codings_and_lets_an_empty_body_through():
    for name in ("br_plain", "zstd_plain", "unknown_encoding"):
        spec = SPECS[name]
        with pytest.raises(ValueError, match="unsupported encoding"):
            decode_strict(spec["body"], spec["header"])
    assert decode_strict(b"", "gzip") == b""
    assert decode_strict(b"", "br") == b""


def test_a_gzip_chain_decodes_layer_by_layer():
    spec = SPECS["gzip_double_list"]
    assert decode_strict(spec["body"], spec["header"]) == PAYLOAD
