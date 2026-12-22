"""The recorded JSON in results/ still says what the article says."""
from __future__ import annotations

import json
import pathlib

RESULTS = pathlib.Path(__file__).resolve().parent.parent / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["sysctl"]["tcp_fin_timeout"] == "60"
    assert host["sysctl"]["tcp_tw_reuse"] == "2"
    assert host["cells"] == 13
    assert host["groups"] == {"client_left": 3, "server_left": 4, "http": 2,
                              "asyncio": 2, "process": 1, "backlog": 1}


def test_cells_meta_and_summary():
    matrix = load("02_cells")
    assert matrix["meta"]["cells"] == 13
    assert matrix["meta"]["runs_each"] == 7
    assert matrix["meta"]["runs_total"] == 91
    assert matrix["meta"]["settle_ms"] == 150
    assert matrix["summary"]["identical_cells"] == 13
    assert matrix["summary"]["close_wait_cells"] == 8
    for name, cell in matrix["cells"].items():
        assert cell["identical_runs"] == 7, name


def test_cells_states():
    cells = load("02_cells")["cells"]
    expected = {
        "hold_unread": ("CLOSE_WAIT", True, "FIN_WAIT2", False),
        "hold_after_eof": ("CLOSE_WAIT", True, "FIN_WAIT2", False),
        "read_eof_then_close": ("none", False, "TIME_WAIT", False),
        "close_first": ("FIN_WAIT2", False, "CLOSE_WAIT", True),
        "shutdown_wr": ("FIN_WAIT2", True, "CLOSE_WAIT", True),
        "reset_unread": ("none", False, "none", False),
        "reset_after_client_close": ("none", False, "none", False),
        "http_keepalive": ("none", False, "TIME_WAIT", False),
        "http_blocked_handler": ("CLOSE_WAIT", True, "FIN_WAIT2", False),
        "asyncio_default": ("none", False, "TIME_WAIT", False),
        "asyncio_eof_true": ("CLOSE_WAIT", True, "FIN_WAIT2", False),
        "child_exit": ("CLOSE_WAIT", True, "FIN_WAIT2", False),
        "backlog_unaccepted": ("CLOSE_WAIT", False, "FIN_WAIT2", False),
    }
    assert set(cells) == set(expected)
    for name, (srv, srv_held, cli, cli_held) in expected.items():
        cell = cells[name]
        assert cell["server"]["state"] == srv, name
        assert cell["server"]["held"] is srv_held, name
        assert cell["client"]["state"] == cli, name
        assert cell["client"]["held"] is cli_held, name


def test_cells_extras_and_after():
    cells = load("02_cells")["cells"]
    assert cells["close_first"]["extra"]["client_read"] == "b''"
    assert cells["shutdown_wr"]["extra"]["client_read"] == "b''"
    assert cells["reset_unread"]["extra"]["client_error"] == "ConnectionResetError(104)"
    assert cells["child_exit"]["extra"]["owner_comm"] == "python3"
    assert cells["child_exit"]["extra"]["owner_is_child"] is True
    backlog = cells["backlog_unaccepted"]
    assert backlog["extra"]["listen_port_present"] is True
    assert backlog["extra"]["server_inode"] == 0
    assert backlog["extra"]["ss_row_found"] is True
    assert backlog["extra"]["ss_process_shown"] is False
    for name in ("http_blocked_handler", "child_exit", "backlog_unaccepted"):
        after = cells[name]["after"]
        assert after["server"]["state"] == "none"
        assert after["client"]["state"] == "none"
    for name in ("hold_unread", "hold_after_eof", "read_eof_then_close", "close_first",
                 "shutdown_wr", "reset_unread", "reset_after_client_close", "http_keepalive",
                 "asyncio_default", "asyncio_eof_true"):
        assert cells[name]["after"] is None, name


def test_timing_record():
    timing = load("04_timing")
    assert timing["meta"]["runs"] == 7
    m = timing["measurements"]
    assert set(m) == {"cw_state_ms", "recv_eof_ms", "finwait2_reader_ms",
                      "finwait2_unread_ms", "finwait2_fin_only_ms", "asyncio_close_ms",
                      "http_close_ms"}
    for key, row in m.items():
        assert len(row["values"]) == 7, key
        assert row["min"] == min(row["values"]), key
        assert row["max"] == max(row["values"]), key
        assert row["min"] <= row["median"] <= row["max"], key
    assert m["cw_state_ms"]["median"] < 1.0
    assert m["recv_eof_ms"]["median"] < 1.0
    assert m["finwait2_unread_ms"]["median"] > 30
    assert m["finwait2_fin_only_ms"]["median"] < 10


def test_orphan_record():
    orphan = load("05_orphan")
    assert orphan["meta"]["tcp_fin_timeout"] == 60
    assert orphan["meta"]["connections_per_type"] == 3
    assert orphan["meta"]["poll_s"] == 0.05
    for key in ("fin_wait2", "time_wait"):
        row = orphan[key]
        assert row["connections"] == 3
        assert len(row["gone_at_s"]) == 3
        assert all(55 <= value <= 70 for value in row["gone_at_s"]), key
        assert row["min"] == min(row["gone_at_s"])
        assert row["max"] == max(row["gone_at_s"])
        assert row["min"] <= row["median"] <= row["max"]
        assert row["at_1s"]["client"] in ("FIN_WAIT2", "TIME_WAIT")
        assert row["at_30s"]["client"] in ("FIN_WAIT2", "TIME_WAIT")
        assert row["identical_runs"] == 3
    assert orphan["fin_wait2"]["at_end"]["server"] == "CLOSE_WAIT"
    assert orphan["fin_wait2"]["at_end"]["client"] == "none"
    assert orphan["time_wait"]["at_end"] == {"server": "none", "client": "none"}


def test_framework_record():
    framework = load("08_framework")
    assert framework["meta"]["cells"] == 6
    assert framework["meta"]["runs_each"] == 5
    assert framework["meta"]["runs_total"] == 30
    assert framework["meta"]["nginx_installed"] is False
    assert framework["meta"]["nginx_measured"] is False
    assert framework["summary"]["identical_cells"] == 6
    cells = framework["cells"]
    assert set(cells) == {"uvicorn_keepalive", "uvicorn_slow_handler", "uvicorn_slow_sync",
                          "uvicorn_keepalive_idle", "gunicorn_keepalive_held",
                          "gunicorn_slow_handler"}
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5, name
    assert cells["uvicorn_keepalive"]["server"]["state"] == "none"
    assert cells["uvicorn_keepalive"]["client"]["state"] == "TIME_WAIT"
    assert cells["uvicorn_slow_handler"]["server"]["state"] == "none"
    assert cells["uvicorn_slow_sync"]["server"]["state"] == "none"
    idle = cells["uvicorn_keepalive_idle"]
    assert idle["server"] == {"state": "FIN_WAIT2", "held": False, "inode": 0}
    assert idle["client"]["state"] == "CLOSE_WAIT" and idle["client"]["held"] is True
    assert 4900 <= idle["close_ms"]["median"] <= 5200
    gunicorn = cells["gunicorn_keepalive_held"]
    assert gunicorn["server"]["state"] == "FIN_WAIT2" and gunicorn["server"]["held"] is True
    assert gunicorn["client"]["state"] == "CLOSE_WAIT" and gunicorn["client"]["held"] is True
    assert gunicorn["after"]["server"] == {"state": "FIN_WAIT2", "held": False, "inode": 0}
    assert gunicorn["after"]["client"]["state"] == "CLOSE_WAIT"
    assert 1900 <= gunicorn["close_ms"]["median"] <= 2100
    slow = cells["gunicorn_slow_handler"]
    assert slow["server"]["state"] == "CLOSE_WAIT" and slow["server"]["held"] is True
    assert slow["client"]["state"] == "FIN_WAIT2"
    assert slow["after"]["server"]["state"] == "none"
    assert "force_close()" in framework["source_facts"]["gunicorn_sync_force_close"]
    assert "timeout=2.0" in framework["source_facts"]["gunicorn_close_graceful"]


def test_ipv6_record():
    ipv6 = load("09_ipv6")
    assert ipv6["meta"]["attempts"] == 3
    assert ipv6["meta"]["closewait_reads_tcp6"] is False
    assert len(ipv6["attempts"]) == 3
    assert ipv6["family_supported"] in (True, False)
    if not ipv6["family_supported"]:
        assert all(item["ok"] is False for item in ipv6["attempts"])
        assert ipv6["errno"] == 97
        assert ipv6["errno_name"] == "EAFNOSUPPORT"
        assert ipv6["measured"] is False


def test_bulk_record():
    bulk = load("03_bulk")
    run = bulk["run"]
    assert bulk["meta"]["bulk"] == 200
    assert bulk["runs_identical"] is True
    assert run["leak_rst"]["server_close_wait"] == 200
    assert run["leak_rst"]["client_fin_wait2"] == 200
    assert run["leak_rst"]["fds_added"] == 200
    assert run["leak_rst"]["owner_is_self"] is True
    assert run["leak_rst"]["owner_fd_holds_inode"] is True
    assert run["after_rst_close"]["server_close_wait"] == 0
    assert run["after_rst_close"]["fds_added"] == 0
    assert run["after_clean_close"]["client_time_wait"] == 200
    assert run["after_clean_close"]["fds_added"] == 0


def test_inode_record():
    inode = load("07_inode")
    assert inode["identical_runs"] == 3
    assert inode["during"]["server_state"] == "FIN_WAIT2"
    assert inode["during"]["row_inode_nonzero"] is True
    assert inode["after"]["server_state"] == "TIME_WAIT"
    assert inode["after"]["row_inode_zero"] is True
    assert inode["after"]["fd_open"] is True
    assert inode["after"]["held_flag"] is False


def test_example_record():
    example = load("06_example")
    out = example["stdout"]
    assert "after client close: server=CLOSE_WAIT held=true client=FIN_WAIT2 held=false" in out
    assert "verdict=app_holds_socket owned=1 unowned=0" in out
    assert "after server close: server=none client=TIME_WAIT held=false" in out
    assert "verdict=no_close_wait owned=0 unowned=0" in out
    assert "in the listen backlog (accept not called): server=CLOSE_WAIT held=false" in out
    assert "verdict=unaccepted_backlog owned=0 unowned=1" in out


def test_mixed_record():
    mixed = load("11_mixed")
    assert mixed["meta"]["runs"] == 3
    assert mixed["meta"]["backlog"] == 50
    assert mixed["meta"]["listen_backlog"] == 64
    assert mixed["identical_runs"] == 3
    assert mixed["verdict"] == "mixed"
    assert mixed["owned"] == 1 and mixed["unowned"] == 50
    assert mixed["server_close_wait_rows"] == 51
    assert mixed["held_rows"] == 1
    assert mixed["inode_zero_rows"] == 50
    assert mixed["accept_queue_rows"] == 50
    assert mixed["after_close_rows"] == 0
    assert mixed["listening"] == [mixed["port"]]
    owner = mixed["owner"]
    assert owner["pid_is_self"] is True
    assert owner["fd_matches_inode"] is True
    for run in mixed["runs"]:
        assert run["verdict"] == "mixed"
        assert run["owned"] == 1 and run["unowned"] == 50
        assert run["all_unowned_inode_zero"] is True
        assert run["all_unowned_accept_queue"] is True
        assert run["accept_queue_rows"] == 50
        assert run["counts"]["CLOSE_WAIT"] == 51
        assert run["after_close_rows"] == 0


def test_mixed_record_note_matches_module():
    import closewait as cw
    mixed = load("11_mixed")
    assert mixed["note"] == cw.VERDICT_NOTES["mixed"]
    for run in mixed["runs"]:
        assert run["note"] == cw.VERDICT_NOTES["mixed"]


def test_close_end_record():
    end = load("10_cw_end")
    assert end["meta"]["runs"] == 7
    assert end["meta"]["keepalive"] == {"idle_s": 1, "interval_s": 1, "probes": 2}
    assert end["meta"]["lsof_installed"] is False
    assert end["meta"]["ss_available"] is True
    rst = end["peer_rst"]
    assert rst["runs"] == 7 and rst["identical_runs"] == 7
    assert rst["before"]["server"]["state"] == "CLOSE_WAIT" and rst["before"]["server"]["held"]
    assert rst["before"]["client"]["state"] == "FIN_WAIT2" and rst["before"]["client"]["held"]
    assert rst["after"]["server"]["state"] == "none"
    assert rst["after"]["client"]["state"] == "none"
    assert rst["server_fd_open"] is True
    assert rst["so_error"] == 32 and rst["so_error_name"] == "EPIPE"
    assert rst["ss_close_wait"] == {"rc": 0, "stderr": "Cannot open netlink socket: Protocol not supported",
                                    "row_found": True, "process_shown": True}
    shut = end["server_shutdown_wr"]
    assert shut["runs"] == 7 and shut["identical_runs"] == 7
    assert shut["before"]["server"]["state"] == "CLOSE_WAIT" and shut["before"]["server"]["held"]
    assert shut["before"]["client"]["state"] == "FIN_WAIT2"
    assert shut["before"]["client"]["held"] is False
    assert shut["after"]["server"]["state"] == "none"
    assert shut["after"]["client"]["state"] == "TIME_WAIT"
    assert shut["server_fd_open"] is True
    assert shut["so_error"] == 0
    keep = end["keepalive_probe"]
    assert keep["connections"] == 7
    assert keep["server_at_30s"] == ["CLOSE_WAIT"]
    assert keep["server_held_at_30s"] == [True]
    assert keep["server_fd_open_runs"] == 7
    assert keep["so_error"] == [32] and keep["so_error_name"] == ["EPIPE"]
    assert keep["server_after_client"] is True
    gone = keep["server_gone_s"]
    assert len(gone["values"]) == 7
    assert gone["min"] == min(gone["values"]) and gone["max"] == max(gone["values"])
    assert 55 <= gone["median"] <= 70
    assert all(keep["client_gone_s"]["values"][i] < gone["values"][i] for i in range(7))
