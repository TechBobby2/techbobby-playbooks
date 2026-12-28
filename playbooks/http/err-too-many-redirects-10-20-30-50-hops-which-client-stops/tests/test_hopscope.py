"""Unit tests for sandbox/hopscope.py."""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sandbox"))
import hopscope  # noqa: E402

MESSAGES = {
    "requests": "requests.exceptions.TooManyRedirects: Exceeded 30 redirects.",
    "httpx": "httpx.TooManyRedirects: Exceeded maximum allowed redirects.",
    "aiohttp": "aiohttp.client_exceptions.TooManyRedirects: 0, message='', url='http://x/hop/10'",
    "urllib": "urllib.error.HTTPError: HTTP Error 302: The HTTP server returned a redirect error "
              "that would lead to an infinite loop.",
    "curl": "curl: (47) Maximum (50) redirects followed",
    "chromium": "Page.goto: net::ERR_TOO_MANY_REDIRECTS at http://127.0.0.1:1/hop/20",
}


@pytest.mark.parametrize("client", list(MESSAGES))
def test_classify(client):
    assert hopscope.classify(MESSAGES[client]) == client


@pytest.mark.parametrize("client", list(MESSAGES))
def test_classify_case_insensitive(client):
    assert hopscope.classify(MESSAGES[client].upper()) == client


def test_curl_libcurl_wording():
    assert hopscope.classify("curl: (47) Number of redirects hit maximum amount") == "curl"
    assert hopscope.classify("CURLE_TOO_MANY_REDIRECTS (47)") == "curl"
    out = hopscope.parse_error("curl: (47) Number of redirects hit maximum amount")
    assert out["limit"] == 50 and out["exit_code"] == 47


def test_curl_custom_limit_from_message():
    out = hopscope.parse_error("curl: (47) Maximum (20) redirects followed")
    assert out["limit"] == 20


def test_messages_without_closing_period():
    assert hopscope.classify("Exceeded 30 redirects") == "requests"
    assert hopscope.classify("Exceeded maximum allowed redirects") == "httpx"


def test_classify_unknown():
    assert hopscope.classify("connection reset by peer") == "unknown"


def test_chromium_without_net_prefix():
    assert hopscope.classify("ERR_TOO_MANY_REDIRECTS") == "chromium"
    assert hopscope.classify("err_too_many_redirects") == "chromium"
    out = hopscope.parse_error("ERR_TOO_MANY_REDIRECTS")
    assert out["client"] == "chromium" and out["limit"] == 20
    assert out["largest_chain"] == 19


def test_ambiguous_two_clients_raises():
    text = ("requests.exceptions.TooManyRedirects: Exceeded 30 redirects.\n"
            "httpx.TooManyRedirects: Exceeded maximum allowed redirects.")
    with pytest.raises(ValueError, match="ambiguous"):
        hopscope.classify(text)
    with pytest.raises(ValueError, match="ambiguous"):
        hopscope.parse_error(text)


def test_parse_error_exit_and_limits():
    curl = hopscope.parse_error(MESSAGES["curl"])
    assert curl["client"] == "curl" and curl["limit"] == 50 and curl["exit_code"] == 47
    req = hopscope.parse_error(MESSAGES["requests"])
    assert req["limit"] == 30 and req["largest_chain"] == 30
    aio = hopscope.parse_error(MESSAGES["aiohttp"])
    assert aio["limit"] == 10 and aio["largest_chain"] == 9


def test_parse_error_unknown_raises():
    with pytest.raises(ValueError):
        hopscope.parse_error("boom")


@pytest.mark.parametrize("code", [301, 302, 303])
def test_post_becomes_get(code):
    assert hopscope.next_method(code, "POST") == "GET"
    assert hopscope.body_kept(code) is False


@pytest.mark.parametrize("code", [307, 308])
def test_307_308_keep_post(code):
    assert hopscope.next_method(code, "POST") == "POST"
    assert hopscope.body_kept(code) is True


def test_safe_methods_unchanged():
    for code in hopscope.CODES:
        assert hopscope.next_method(code, "HEAD") == "HEAD"
        assert hopscope.next_method(code, "GET") == "GET"


def test_next_method_rejects_non_redirect():
    with pytest.raises(ValueError):
        hopscope.next_method(200, "GET")


@pytest.mark.parametrize("code", [300, 304, 305, 306, 399, 200])
def test_non_redirect_codes_rejected(code):
    with pytest.raises(ValueError):
        hopscope.next_method(code, "POST")
    with pytest.raises(ValueError):
        hopscope.body_kept(code)


def test_followable_requires_location_and_redirect_code():
    assert hopscope.followable(301) is True
    assert hopscope.followable(307, has_location=True) is True
    assert hopscope.followable(301, has_location=False) is False
    assert hopscope.followable(302, False) is False
    assert hopscope.followable(304) is False
    assert hopscope.followable(300) is False
    assert hopscope.followable(200) is False


def test_gate_zero_is_within():
    assert hopscope.gate("aiohttp", 0) == "within"


def test_gate_edges():
    assert hopscope.gate("requests", 30) == "within"
    assert hopscope.gate("requests", 31) == "over-cap"
    assert hopscope.gate("aiohttp", 9) == "within"
    assert hopscope.gate("aiohttp", 10) == "over-cap"
    assert hopscope.gate("chromium", 19) == "within"
    assert hopscope.gate("chromium", 20) == "over-cap"


def test_gate_invalid():
    with pytest.raises(ValueError):
        hopscope.gate("requests", -1)
    with pytest.raises(ValueError):
        hopscope.gate("wget", 1)


def test_explain_without_redirects():
    out = hopscope.explain(MESSAGES["requests"])
    assert out["gate"] == "unknown" and "count the hops" in out["action"]


def test_explain_requests_31():
    out = hopscope.explain(MESSAGES["requests"], 31)
    assert out["gate"] == "over-cap"


def test_explain_requests_custom_limit_5():
    text = "requests.exceptions.TooManyRedirects: Exceeded 5 redirects."
    assert hopscope.parse_error(text)["limit"] == 5
    assert hopscope.explain(text, 5)["gate"] == "within"
    assert hopscope.explain(text, 6)["gate"] == "over-cap"


def test_explain_curl_custom_limit_20():
    text = "curl: (47) Maximum (20) redirects followed"
    assert hopscope.explain(text, 20)["gate"] == "within"
    assert hopscope.explain(text, 21)["gate"] == "over-cap"


def test_gate_with_limit_keeps_off_by_one_clients():
    assert hopscope.gate("requests", 5, 5) == "within"
    assert hopscope.gate("requests", 6, 5) == "over-cap"
    assert hopscope.gate("aiohttp", 2, 3) == "within"
    assert hopscope.gate("aiohttp", 3, 3) == "over-cap"
    assert hopscope.gate("chromium", 19, 20) == "within"
    assert hopscope.gate("chromium", 20, 20) == "over-cap"
    with pytest.raises(ValueError, match="non-negative"):
        hopscope.gate("requests", 1, -1)


def test_gate_limit_zero_is_allowed():
    # curl --max-redirs 0 prints "Maximum (0) redirects followed"; the first hop is over it.
    zero = "curl: (47) Maximum (0) redirects followed"
    parsed = hopscope.parse_error(zero)
    assert parsed["client"] == "curl" and parsed["limit"] == 0 and parsed["exit_code"] == 47
    assert hopscope.gate("curl", 0, 0) == "within"
    assert hopscope.gate("curl", 1, 0) == "over-cap"
    assert hopscope.gate("requests", 0, 0) == "within"
    assert hopscope.gate("requests", 1, 0) == "over-cap"
    assert hopscope.gate("aiohttp", 0, 0) == "over-cap"
    assert hopscope.explain(zero, 0)["gate"] == "within"
    assert hopscope.explain(zero, 1)["gate"] == "over-cap"


def test_gate_negative_limit_message():
    with pytest.raises(ValueError, match="^limit must be non-negative$"):
        hopscope.gate("curl", 0, -1)
    with pytest.raises(ValueError, match="^redirects must be zero or positive$"):
        hopscope.gate("curl", -1, 0)


def test_explain_urllib_within_points_at_loop():
    out = hopscope.explain(MESSAGES["urllib"], 9)
    assert out["gate"] == "within"
    assert "max_repeats=4" in out["action"]


def test_explain_urllib_action():
    out = hopscope.explain(MESSAGES["urllib"], 11)
    assert "max_repeats=4" in out["action"]


def test_cli_json(capsys):
    code = hopscope.main(["--text", MESSAGES["httpx"], "--json"])
    assert code == 0
    assert '"client": "httpx"' in capsys.readouterr().out


def test_cli_bad_text(capsys):
    code = hopscope.main(["--text", "boom"])
    assert code == 2
    assert "no known redirect error" in capsys.readouterr().err


def test_cli_ambiguous(capsys):
    code = hopscope.main(["--text", "Exceeded 30 redirects. Exceeded maximum allowed "
                                   "redirects."])
    assert code == 2
    assert "ambiguous" in capsys.readouterr().err


def test_cli_exit_code(capsys):
    assert hopscope.main(["--exit-code", "47"]) == 0
    assert "too many redirects" in capsys.readouterr().out
    assert hopscope.main(["--exit-code", "46"]) == 2
    assert hopscope.main(["--code", "304"]) == 2
    assert hopscope.main(["--text", MESSAGES["requests"].upper()]) == 0
    capsys.readouterr()


def test_limits_table():
    assert hopscope.LIMITS["aiohttp"] == 10 and hopscope.LARGEST_CHAIN["aiohttp"] == 9
    assert hopscope.LIMITS["chromium"] == 20 and hopscope.LARGEST_CHAIN["chromium"] == 19
