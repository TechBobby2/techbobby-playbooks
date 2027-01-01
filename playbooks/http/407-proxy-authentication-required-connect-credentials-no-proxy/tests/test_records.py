from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["kernel"].startswith("6.12")
    assert host["cpus"] == 4
    assert host["requests"] == "2.34.2"
    assert host["httpx"] == "0.28.1"
    assert host["aiohttp"] == "3.14.5"
    assert host["curl"].startswith("curl 8.14.1")
    assert host["urllib3"] == "2.8.0"


def test_attempts_counts():
    record = load("02_attempts")
    summary = record["summary"]
    assert summary["clients"] == 5 and summary["schemes"] == 2
    assert summary["cases"] == 10 and summary["runs_each"] == 5
    assert summary["total_runs"] == 50
    assert summary["identical_cells"] == 10


def test_attempts_plain_http_returns_407_without_raising():
    cells = load("02_attempts")["cells"]
    for client in ("requests", "httpx", "aiohttp", "curl"):
        cell = cells[f"{client}_http"]
        assert cell["outcome"]["kind"] == "status"
        assert cell["outcome"]["status"] == 407
        assert cell["outcome"]["body"] == "proxy says no"
        assert cell["wire"]["proxy_authorization"] is False
        assert cell["wire"]["line"].startswith("GET http://127.0.0.1:<port>/x HTTP/1.1")
    urllib_cell = cells["urllib_http"]
    assert urllib_cell["outcome"]["kind"] == "http_error"
    assert urllib_cell["outcome"]["message"] == "HTTP Error 407: Proxy Authentication Required"


def test_attempts_https_connect_raises_or_exits():
    cells = load("02_attempts")["cells"]
    assert cells["requests_https"]["outcome"]["exc_type"] == "ProxyError"
    assert "Tunnel connection failed: 407 Proxy Authentication Required" in \
        cells["requests_https"]["outcome"]["message"]
    assert cells["httpx_https"]["outcome"]["exc_type"] == "ProxyError"
    assert cells["httpx_https"]["outcome"]["message"] == "407 Proxy Authentication Required"
    assert cells["urllib_https"]["outcome"]["exc_type"] == "URLError"
    assert cells["aiohttp_https"]["outcome"]["exc_type"] == "ClientHttpProxyError"
    assert cells["curl_https"]["outcome"]["kind"] == "exit"
    assert cells["curl_https"]["outcome"]["rc"] == 56
    assert cells["curl_https"]["outcome"]["stderr"] == "curl: (56) CONNECT tunnel failed, response 407"
    for client in ("requests", "httpx", "urllib", "aiohttp", "curl"):
        assert cells[f"{client}_https"]["wire"]["line"].startswith("CONNECT 127.0.0.1:<port> HTTP/1.1")


def test_attempts_wire_forms():
    cells = load("02_attempts")["cells"]
    assert cells["requests_http"]["wire"]["headers"] == ["host", "user-agent", "accept-encoding",
                                                         "accept", "connection"]
    assert cells["httpx_http"]["wire"]["headers"] == ["host", "accept", "accept-encoding",
                                                      "connection", "user-agent"]
    assert cells["urllib_http"]["wire"]["headers"] == ["accept-encoding", "host", "user-agent",
                                                       "connection"]
    assert cells["aiohttp_http"]["wire"]["headers"] == ["host", "accept", "accept-encoding",
                                                        "user-agent"]
    assert cells["curl_http"]["wire"]["headers"] == ["host", "user-agent", "accept",
                                                     "proxy-connection"]
    assert cells["requests_https"]["wire"]["headers"] == ["host"]
    assert cells["httpx_https"]["wire"]["headers"] == ["host", "accept"]
    assert cells["curl_https"]["wire"]["headers"] == ["host", "user-agent", "proxy-connection"]
    for client in ("requests", "httpx", "urllib", "aiohttp", "curl"):
        assert cells[f"{client}_http"]["wire"]["proxy_authorization"] is False
        assert cells[f"{client}_https"]["wire"]["proxy_authorization"] is False


def test_credentials_counts():
    record = load("03_credentials")
    summary = record["summary"]
    assert summary["cases"] == 21 and summary["runs_each"] == 5
    assert summary["total_runs"] == 105
    assert summary["identical_cells"] == 21
    assert summary["encoded_ok_success"] == 10
    assert summary["encoded_token_seen"] == "user:p@ss"
    assert summary["encoded_requests_proxy"] == 1
    assert summary["wrong_http_status_407"] == 5
    assert summary["wrong_https_raised"] == 5
    assert summary["handler_requests"] == 2
    assert summary["handler_first_auth"] is False
    assert summary["handler_status"] == 200


def test_credentials_cells():
    cells = load("03_credentials")["cells"]
    for client in ("requests", "httpx", "urllib", "aiohttp", "curl"):
        for scheme in ("http", "https"):
            cell = cells[f"encoded_ok_{client}_{scheme}"]
            assert cell["outcome"]["status"] == 200
            assert cell["token"] == "user:p@ss"
            assert cell["requests_to_proxy"] == 1
    handler = cells["handler_urllib_http"]
    assert handler["requests_to_proxy"] == 2
    assert handler["token"] is None and handler["second_token"] == "user:p@ss"
    assert handler["auth_ok_first"] is False


def test_env_counts_and_views():
    record = load("04_env")
    summary = record["summary"]
    assert summary["cases"] == 18 and summary["clients"] == 5
    assert summary["runs_each"] == 5
    assert summary["total_runs"] == 450
    assert summary["identical_cells"] == 90
    assert summary["ok_cells"] == 90
    assert summary["proxied_cells"] == 42 and summary["direct_cells"] == 48
    cells = record["cells"]

    def via(case, client):
        return cells[f"{case}|{client}"]["via"]

    assert via("HTTP_PROXY_upper", "requests") == "A"
    assert via("HTTP_PROXY_upper", "curl") == "direct"
    assert via("http_proxy_lower", "curl") == "A"
    assert via("both_lower_wins", "requests") == "B"
    assert via("upper_request_method", "requests") == "direct"
    assert via("lower_request_method", "requests") == "A"
    assert via("ALL_PROXY_upper", "urllib") == "direct"
    assert via("ALL_PROXY_upper", "requests") == "A"
    assert via("HTTP_PROXY_upper", "aiohttp") == "direct"
    assert via("no_proxy_cidr", "requests") == "direct"
    assert via("no_proxy_cidr", "httpx") == "A"
    assert via("no_proxy_cidr", "urllib") == "A"
    assert via("no_proxy_cidr", "curl") == "direct"
    assert via("no_proxy_exact", "curl") == "direct"
    assert via("no_proxy_star", "curl") == "direct"
    assert via("no_proxy_localhost", "requests") == "A"
    # curl reads NO_PROXY only when the proxy variable is lower-case http_proxy.
    assert via("no_proxy_localhost", "curl") == "A"
    assert via("no_proxy_suffix", "requests") == "direct"
    assert via("no_proxy_suffix", "curl") == "A"
    assert via("no_proxy_right_port", "requests") == "A"
    assert via("no_proxy_right_port", "httpx") == "direct"
    assert via("no_proxy_right_port", "urllib") == "direct"
    assert via("no_proxy_right_port", "curl") == "A"
    assert via("no_proxy_wrong_port", "curl") == "A"
    assert via("https_http_only", "requests") == "direct"


def test_env_trust_env_block():
    record = load("04_env")
    block = record["trust_env"]
    assert block["runs_each"] == 5 and block["total_runs"] == 40
    assert len(block["cases"]) == 8
    cells = block["cells"]
    assert cells["HTTP_PROXY_upper"]["via"] == "A"
    assert cells["ALL_PROXY_upper"]["via"] == "direct"
    assert cells["all_proxy_lower"]["via"] == "direct"
    assert cells["no_proxy_exact"]["via"] == "direct"
    assert cells["no_proxy_cidr"]["via"] == "A"
    assert cells["no_proxy_right_port"]["via"] == "A"
    assert cells["no_proxy_wrong_port"]["via"] == "A"
    assert cells["https_upper"]["via"] == "A"
    for cell in cells.values():
        assert cell["identical_runs"] == 5 and cell["ok"] is True


def test_env_session_proxies_block():
    record = load("04_env")
    block = record["session_proxies"]
    assert block["cases"] == 1 and block["runs_each"] == 5 and block["total_runs"] == 5
    assert block["identical_runs"] == 5
    assert block["via"] == "A" and block["env_wins"] == 5 and block["session_wins"] == 0
    assert block["env_requests"] == 1 and block["session_requests"] == 0
    assert block["status"] == 200 and block["ok"] is True
    assert all(run["via"] == "A" for run in block["runs"])


def test_cost_rows():
    record = load("05_cost")
    summary = record["summary"]
    assert summary["layouts"] == 6 and summary["reps"] == 5 and summary["calls"] == 100
    assert summary["total_requests"] == 3000
    rows = record["rows"]
    assert rows["direct_http"]["requests_to_proxy"] == 0
    assert rows["proxy_http_keepalive"]["requests_to_proxy"] == 100
    assert rows["direct_https_per_request"]["requests_to_proxy"] == 0
    assert rows["proxy_https_keepalive"]["requests_to_proxy"] == 1
    assert rows["proxy_https_per_request"]["requests_to_proxy"] == 100
    assert rows["proxy_https_per_request"]["median_ms"] > rows["proxy_https_keepalive"]["median_ms"]
    assert rows["direct_https_per_request"]["median_ms"] > rows["direct_https"]["median_ms"] * 5
    assert rows["proxy_https_per_request"]["median_ms"] > rows["direct_https_per_request"]["median_ms"]
    assert rows["proxy_https_per_request"]["median_ms"] - rows["direct_https_per_request"]["median_ms"] < 1.0
    assert rows["proxy_http_keepalive"]["median_ms"] > rows["direct_http"]["median_ms"]
    for row in rows.values():
        assert row["proxy_requests_identical"] is True


def test_quickfix_rows():
    record = load("06_quickfix")
    summary = record["summary"]
    assert summary["layouts"] == 5 and summary["runs_each"] == 5
    assert summary["total_runs"] == 25
    assert summary["changed_lines"] == [28] and summary["total_lines"] == 35
    assert summary["before_rc"] == 1 and summary["after_rc"] == 0
    assert summary["before_error"] == "HTTPError 407 Proxy Authentication Required"
    assert summary["after_stdout"] == "200 origin-ok"
    assert summary["handler_stdout"] == "200 origin-ok requests 2"
    assert summary["requests_stdout"] == "status 407 proxy says no"
    assert summary["curl_stdout"] == "rc 0 body proxy says no"
    assert summary["identical_all"] == 5
    assert summary["silent_layouts"] == 2


def test_sources_record():
    record = load("07_sources")
    assert record["verified"] == record["total"] == 25
    assert record["docs_total"] == 19 and record["source_total"] == 6
    assert all(quote["verified"] for quote in record["quotes"])
    keys = {quote["key"] for quote in record["quotes"]}
    assert {"rfc_407", "rfc_absolute_form", "client_tunnel", "request_proxy_bypass_env"} <= keys


def test_upstream_record():
    record = load("11_upstream")
    assert record["files_total"] == 9
    assert record["files_identical"] == 9
    assert record["quotes_total"] == 25
    assert record["quotes_verified_live"] == 25


def test_module_record():
    record = load("08_module")
    summary = record["summary"]
    assert summary["checks"] == 49 and summary["checks_runs_each"] == 5
    assert summary["total_check_runs"] == 245
    assert summary["checks_ok"] == 49 and summary["checks_identical"] == 49
    assert record["cells"]["classify_curl_0_status_407"]["result"] == "proxy_407"
    assert record["cells"]["classify_curl_0_status_407_str"]["result"] == "proxy_407"
    assert record["cells"]["classify_curl_0_status_407_spaced"]["result"] == "proxy_407"
    assert record["cells"]["classify_curl_0_status_000_str"]["result"] == "ok"
    assert record["cells"]["classify_curl_0_status_unparsed"]["result"] == "ok"
    assert record["cells"]["classify_curl_22_407"]["result"] == "proxy_407"
    assert record["cells"]["classify_curl_22_other"]["result"] == "http_error"
    assert record["cells"]["classify_curl_6_host"]["result"] == "host_unresolved"
    assert record["cells"]["classify_curl_5_proxy"]["result"] == "proxy_unreachable"
    assert summary["stress_runs"] == 5 and summary["stress_rounds"] == 50
    assert summary["stress_calls"] == 10000
    assert summary["stress_errors"] == 0


def test_edges_record():
    record = load("09_edges")
    summary = record["summary"]
    assert summary["cases"] == 15 and summary["runs_each"] == 5
    assert summary["total_runs"] == 75 and summary["identical"] == 15
    cells = record["cells"]
    assert cells["hierarchy_requests"]["result"] == \
        "ConnectionError=True RequestException=True OSError=True"
    assert cells["hierarchy_httpx"]["result"] == "TransportError=True HTTPError=True OSError=False"
    assert cells["hierarchy_aiohttp"]["result"] == \
        "ClientResponseError=True ClientConnectionError=False ClientError=True"
    assert cells["hierarchy_urllib"]["result"] == "OSError=True HTTPError=False"
    assert "Tunnel failed" not in cells["requests_cause_chain"]["result"]
    assert "OSError: Tunnel connection failed: 407 Proxy Authentication Required" in \
        cells["requests_cause_chain"]["result"]
    assert cells["curl_fail_http407"]["result"] == \
        "exit 22 curl: (22) The requested URL returned error: 407"
    assert cells["407_without_challenge"]["result"] == "requests=407 urllib=HTTPError 407"
    assert cells["origin_401_through_proxy"]["result"] == "status=401 body=who are you"
    assert cells["socks_without_pysocks"]["result"] == \
        "InvalidSchema: Missing dependencies for SOCKS support."
    assert cells["getproxies_scan"]["result"] == \
        "both=http://lower:2 upper_only_plus_request_method=None"
    assert cells["manual_proxy_authorization"]["result"] == \
        "status=200 origin_saw_proxy_authorization=False"
    assert cells["urllib_handler_preemptive"]["result"] == \
        "status=200 proxy_authorization_per_request=[False, True]"
    assert cells["httpx_trust_env_off"]["result"] == \
        "trust_env=False:status=200 trust_env=True:ConnectError"


def test_preexisting_record():
    record = load("10_preexisting")
    assert record["total_posts"] == 105
    assert record["title_hits"] == [] and record["core_mentions"] == []
    assert record["slug_collision"] is False and record["title_collision"] is False
    assert record["new_title_chars"] == 65
