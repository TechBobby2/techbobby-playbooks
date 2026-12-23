"""A live re-run of three boundaries against freshly started servers."""
from __future__ import annotations

import common


def test_gunicorn_request_line_live():
    with common.Server("gunicorn") as server:
        found = common.search_boundary(server.port, "line", 3000, 5000)
        assert common.derived("line", found["axis"]) == 4094
        assert found["status"] == 414


def test_aiohttp_field_line_live():
    with common.Server("aiohttp") as server:
        found = common.search_boundary(server.port, "field", 8000, 8400)
        assert common.derived("field", found["axis"]) == 8198
        assert found["status"] == 400


def test_http_server_header_count_live():
    with common.Server("http_server") as server:
        found = common.search_boundary(server.port, "count", 90, 110)
        assert common.derived("count", found["axis"]) == 99
        assert found["status"] == 431
