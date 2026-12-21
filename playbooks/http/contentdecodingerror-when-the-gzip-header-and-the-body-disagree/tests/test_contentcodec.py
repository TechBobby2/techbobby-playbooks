"""Unit tests for contentcodec.py: parsing, strict decoding, diagnosis and classification."""
from __future__ import annotations

import pytest

import cells
import contentcodec as cc

SPECS = cells.build()
PAYLOAD = cells.PAYLOAD

# What diagnose() must say for each of the 27 recorded response cells.
EXPECTED_VERDICTS = {
    "no_ce": "no_encoding",
    "identity": "no_encoding",
    "gzip_ok": "ok",
    "deflate_zlib_ok": "ok",
    "deflate_raw_ok": "ok",
    "gzip_empty": "empty_with_encoding",
    "gzip_204": "empty_with_encoding",
    "gzip_plain": "not_compressed",
    "gzip_404_plain": "not_compressed",
    "gzip_magic_only": "bad_stream",
    "gzip_crc": "checksum_mismatch",
    "deflate_plain": "not_compressed",
    "gzip_trunc_half": "truncated",
    "gzip_trunc_header": "truncated",
    "gzip_trunc_trailer": "truncated",
    "gzip_trunc_trailer8": "truncated",
    "deflate_trunc_half": "truncated",
    "gzip_double_once": "double_encoded",
    "gzip_double_list": "ok",
    "gzip_multi_member": "ok",
    "gzip_trailing": "trailing_data",
    "xgzip": "ok",
    "gzip_upper": "ok",
    "gzip_identity_list": "ok",
    "br_plain": "missing_decoder",
    "zstd_plain": "missing_decoder",
    "unknown_encoding": "unknown_coding",
    "chunked_gzip_ok": "ok",
    "chunked_gzip_plain": "not_compressed",
    "chunked_gzip_trunc_half": "truncated",
    "gzip_close_delimited": "ok",
    "keepalive_gzip_trunc_half": "truncated",
    "head_gzip_ok": "empty_with_encoding",
    "head_gzip_plain": "empty_with_encoding",
    "not_modified_gzip": "empty_with_encoding",
    "not_modified_plain": "no_encoding",
}


def test_parse_encoding_reads_the_header():
    assert cc.parse_encoding(None) == []
    assert cc.parse_encoding("") == []
    assert cc.parse_encoding("gzip") == ["gzip"]
    assert cc.parse_encoding("GZIP") == ["gzip"]
    assert cc.parse_encoding("gzip, identity") == ["gzip", "identity"]
    assert cc.parse_encoding("gzip, gzip") == ["gzip", "gzip"]
    assert cc.parse_encoding(" gzip ,  deflate ") == ["gzip", "deflate"]
    assert cc.parse_encoding("gzip,,deflate") == ["gzip", "deflate"]


def test_decode_body_returns_the_payload_for_the_control_cells():
    for name in ("gzip_ok", "deflate_zlib_ok", "deflate_raw_ok", "xgzip", "gzip_upper",
                 "gzip_double_list", "gzip_multi_member", "gzip_identity_list"):
        spec = SPECS[name]
        assert cc.decode_body(spec["body"], spec["header"]) == PAYLOAD, name
    assert cc.decode_body(SPECS["no_ce"]["body"], None) == PAYLOAD
    assert cc.decode_body(SPECS["identity"]["body"], "identity") == PAYLOAD


def test_empty_body_stays_empty():
    assert cc.decode_body(b"", "gzip") == b""
    assert cc.decode_body(b"", "gzip, gzip") == b""
    assert cc.diagnose("gzip", b"")["verdict"] == "empty_with_encoding"


def test_decode_body_refuses_every_bad_body_with_a_named_reason():
    expected = {
        "gzip_plain": "not_compressed",
        "gzip_404_plain": "not_compressed",
        "gzip_magic_only": "bad_stream",
        "gzip_crc": "checksum_mismatch",
        "deflate_plain": "not_compressed",
        "gzip_trunc_half": "truncated",
        "gzip_trunc_header": "truncated",
        "gzip_trunc_trailer": "truncated",
        "gzip_trunc_trailer8": "truncated",
        "deflate_trunc_half": "truncated",
        "gzip_trailing": "trailing_data",
        "br_plain": "missing_decoder",
        "zstd_plain": "missing_decoder",
        "unknown_encoding": "unknown_coding",
    }
    for name, reason in expected.items():
        spec = SPECS[name]
        with pytest.raises(cc.ContentCodecError) as caught:
            cc.decode_body(spec["body"], spec["header"])
        assert caught.value.reason == reason, name


def test_truncated_trailer_is_refused_not_returned():
    # The HTTP clients returned the full 145 bytes for this cell; the strict decoder refuses.
    spec = SPECS["gzip_trunc_trailer"]
    with pytest.raises(cc.ContentCodecError) as caught:
        cc.decode_body(spec["body"], spec["header"])
    assert caught.value.reason == "truncated"
    assert cc.diagnose(spec["header"], spec["body"])["decoded_bytes"] is None


def test_diagnose_matches_the_expected_verdict_for_every_cell():
    assert len(SPECS) == len(EXPECTED_VERDICTS) == 36
    for name, spec in SPECS.items():
        # HEAD and 304 responses send no body: the wire bytes are what was recorded.
        report = cc.diagnose(spec["header"], spec["wire_body"])
        assert report["verdict"] == EXPECTED_VERDICTS[name], (name, report)
        if report["verdict"] == "ok" and name != "no_ce":
            assert report["decoded_bytes"] == len(PAYLOAD), name


def test_diagnose_double_encoding_leaves_one_gzip_layer():
    report = cc.diagnose("gzip", SPECS["gzip_double_once"]["body"])
    assert report["verdict"] == "double_encoded"
    assert report["decoded_bytes"] == len(cells.GZ)


def test_diagnose_reports_the_header_and_codings():
    report = cc.diagnose("gzip, identity", SPECS["gzip_identity_list"]["body"])
    assert report["codings"] == ["gzip", "identity"]
    assert report["header"] == "gzip, identity"
    assert report["raw_bytes"] == len(cells.GZ)


def test_classify_maps_the_recorded_messages():
    cases = [
        ("requests.exceptions.ContentDecodingError: ('Received response with content-encoding: "
         "gzip, but failed to decode it.', error('Error -3 while decompressing data: incorrect "
         "header check'))", "not_compressed"),
        ("httpx.DecodingError: Error -3 while decompressing data: incorrect data check",
         "checksum_mismatch"),
        ("DecodeError: Error -3 while decompressing data: invalid stored block lengths",
         "bad_stream"),
        ("curl: (61) Error while processing content unencoding: incorrect header check",
         "not_compressed"),
        ("curl: (61) Unrecognized content encoding type. libcurl understands deflate, gzip, br, "
         "zstd content encodings.", "unsupported_encoding"),
        ("400, message='Can not decode content-encoding: brotli (br). Please install `Brotli`'",
         "missing_decoder"),
        ("400, message='Can not decode content-encoding: zstandard (zstd). Please install "
         "`backports.zstd`'", "missing_decoder"),
        ("curl: (23) Failed writing received data to disk/application", "trailing_data"),
    ]
    for text, cause in cases:
        assert cc.classify(text)["cause"] == cause, text
        assert cc.classify(text)["fix"] == cc.CAUSE_FIX[cause]


def test_classify_walks_the_exception_chain():
    zlib_error = ValueError("Error -3 while decompressing data: incorrect header check")
    middle = ValueError("Can not decode content-encoding: gzip")
    middle.__cause__ = zlib_error
    top = RuntimeError("400, message: Can not decode content-encoding: gzip")
    top.__cause__ = middle
    result = cc.classify(top)
    assert result["cause"] == "not_compressed"
    assert result["evidence"] == "incorrect header check"
    assert "RuntimeError" in result["names"] and "ValueError" in result["names"]


def test_classify_reports_unknown_text_honestly():
    result = cc.classify("something else entirely")
    assert result["cause"] == "unknown"
    assert result["layer"] == "not identified"
