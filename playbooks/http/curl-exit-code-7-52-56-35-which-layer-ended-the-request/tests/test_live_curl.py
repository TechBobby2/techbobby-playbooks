"""A live check on this host: the cells that carry the headline codes still answer the same."""
from __future__ import annotations

import pytest

from cells import BY_NAME
from curlcase import ensure_cert, run_cell


@pytest.fixture(scope="module", autouse=True)
def certificates():
    ensure_cert()


@pytest.mark.parametrize("name,exit_code", [("ok_200", 0), ("empty_after_read_fin", 52),
                                            ("close_on_accept", 56), ("read_then_rst", 56),
                                            ("cl100_half_fin", 18),
                                            ("tls_hello_then_close", 35),
                                            ("tls_verify_selfsigned", 60),
                                            ("tls13_client_cert_missing", 56)])
def test_live_cell_keeps_its_exit_code(name, exit_code):
    cell = run_cell(BY_NAME[name], 3)
    assert cell["summary"]["exit"] == exit_code
    assert cell["summary"]["stable"] is True
