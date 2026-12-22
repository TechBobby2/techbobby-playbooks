"""Unit tests for closewait.py: parsing, held rule, pair lookup, owners and diagnose."""
from __future__ import annotations

import os
import pathlib

import closewait as cw

HEADER = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  "
          "timeout inode\n")


def sample_file(tmp_path: pathlib.Path) -> pathlib.Path:
    lines = [
        "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000"
        "        0 1111 1 0000000000000000 100 0 0 10 0",
        "   1: 0100007F:1F90 0100007F:C350 08 00000000:00000100 00:00000000 00000000  1000"
        "        0 2222 1 0000000000000000 100 0 0 10 0",
        "   2: 0100007F:C350 0100007F:1F90 05 00000000:00000000 00:00000000 00000000  1000"
        "        0 0 1 0000000000000000 100 0 0 10 0",
        "   3: 0100007F:2328 0100007F:1F90 06 00000000:00000000 00:00000000 00000000  1000"
        "        0 0 1 0000000000000000 100 0 0 10 0",
    ]
    path = tmp_path / "tcp"
    path.write_text(HEADER + "\n".join(lines) + "\n", encoding="ascii")
    return path


def test_state_names_cover_eleven_codes():
    assert len(cw.STATE_NAMES) == 11
    assert cw.STATE_NAMES["08"] == "CLOSE_WAIT"
    assert cw.STATE_NAMES["05"] == "FIN_WAIT2"
    assert cw.STATE_NAMES["06"] == "TIME_WAIT"


def test_parse_fields(tmp_path):
    rows = cw.parse_proc_net_tcp(str(sample_file(tmp_path)))
    assert len(rows) == 4
    row = rows[1]
    assert (row.local_ip, row.local_port) == ("127.0.0.1", 0x1F90)
    assert (row.remote_ip, row.remote_port) == ("127.0.0.1", 0xC350)
    assert row.state == "CLOSE_WAIT"
    assert row.rx_queue == 0x100
    assert row.inode == 2222
    assert row.uid == 1000


def test_held_rule(tmp_path):
    rows = cw.parse_proc_net_tcp(str(sample_file(tmp_path)))
    assert rows[1].held is True          # CLOSE_WAIT with an inode
    assert rows[2].held is False         # FIN_WAIT2 orphan: inode 0
    time_wait = cw.Row(local_ip="127.0.0.1", local_port=1, remote_ip="127.0.0.1",
                       remote_port=2, state="TIME_WAIT", tx_queue=0, rx_queue=0, uid=0,
                       inode=999, timeout=0)
    assert time_wait.held is False       # TIME_WAIT never counts as held


def test_state_counts_and_find_pair(tmp_path):
    rows = cw.parse_proc_net_tcp(str(sample_file(tmp_path)))
    counts = cw.state_counts(rows)
    assert counts == {"LISTEN": 1, "CLOSE_WAIT": 1, "FIN_WAIT2": 1, "TIME_WAIT": 1}
    server, client = cw.find_pair(rows, 0x1F90, 0xC350)
    assert [row.state for row in server] == ["CLOSE_WAIT"]
    assert [row.state for row in client] == ["FIN_WAIT2"]


def test_find_owners_reads_proc_root(tmp_path):
    pid = tmp_path / "1234"
    (pid / "fd").mkdir(parents=True)
    (pid / "comm").write_text("python3\n", encoding="utf-8")
    os.symlink("socket:[999]", pid / "fd" / "5")
    os.symlink("/dev/null", pid / "fd" / "0")
    (tmp_path / "notapid").mkdir()
    assert cw.find_owners(999, str(tmp_path)) == [(1234, "python3", 5)]
    assert cw.find_owners(12345, str(tmp_path)) == []
    assert cw.find_owners(0, str(tmp_path)) == []


def test_diagnose_verdicts(tmp_path):
    proc = tmp_path / "proc"
    pid = proc / "77"
    (pid / "fd").mkdir(parents=True)
    (pid / "comm").write_text("worker\n", encoding="utf-8")
    os.symlink("socket:[2222]", pid / "fd" / "9")
    rows = cw.parse_proc_net_tcp(str(sample_file(tmp_path)))
    report = cw.diagnose(rows, port=0x1F90, proc_root=str(proc))
    assert report["verdict"] == "app_holds_socket"
    assert report["owned"][0]["owners"] == [(77, "worker", 9)]
    assert report["unowned"] == []
    no_wait = cw.diagnose([row for row in rows if row.state != "CLOSE_WAIT"],
                          port=0x1F90, proc_root=str(proc))
    assert no_wait["verdict"] == "no_close_wait"
    orphan = cw.diagnose(rows, port=0x1F90, proc_root=str(tmp_path / "empty"))
    assert orphan["verdict"] == "orphan_close_wait"


def test_diagnose_unaccepted_backlog(tmp_path: pathlib.Path) -> None:
    lines = [
        "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000"
        "        0 1111 1 0000000000000000 100 0 0 10 0",
        "   1: 0100007F:1F90 0100007F:C350 08 00000000:00000100 00:00000000 00000000  1000"
        "        0 0 1 0000000000000000 100 0 0 10 0",
        "   2: 0100007F:C350 0100007F:1F90 05 00000000:00000000 00:00000000 00000000  1000"
        "        0 0 1 0000000000000000 100 0 0 10 0",
    ]
    path = tmp_path / "tcp"
    path.write_text(HEADER + "\n".join(lines) + "\n", encoding="ascii")
    rows = cw.parse_proc_net_tcp(str(path))
    empty = str(tmp_path / "empty")
    report = cw.diagnose(rows, port=0x1F90, proc_root=empty)
    assert report["verdict"] == "unaccepted_backlog"
    assert report["owned"] == []
    assert report["unowned"][0]["inode"] == 0
    assert report["unowned"][0]["accept_queue"] is True
    assert report["listening"] == [0x1F90]
    assert "accept queue" in report["note"]
    assert "namespace" not in report["note"]
    without_listen = [row for row in rows if row.state != "LISTEN"]
    orphan = cw.diagnose(without_listen, port=0x1F90, proc_root=empty)
    assert orphan["verdict"] == "orphan_close_wait"
    assert orphan["unowned"][0]["accept_queue"] is False
    assert orphan["listening"] == []
    assert orphan["note"].startswith("No owner is visible in this /proc scan.")
    assert "Re-run with sudo first" in orphan["note"]
    assert "another PID namespace" in orphan["note"]
    assert cw.VERDICT_NOTES["orphan_close_wait"] == orphan["note"]
    no_wait = cw.diagnose([row for row in rows if row.state != "CLOSE_WAIT"],
                          port=0x1F90, proc_root=empty)
    assert no_wait["verdict"] == "no_close_wait"


def test_diagnose_mixed_one_held_and_fifty_backlog(tmp_path: pathlib.Path) -> None:
    lines = [
        "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000"
        "        0 1111 1 0000000000000000 100 0 0 10 0",
        "   1: 0100007F:1F90 0100007F:C350 08 00000000:00000100 00:00000000 00000000  1000"
        "        0 2222 1 0000000000000000 100 0 0 10 0",
    ]
    for index in range(50):
        lines.append(
            f"{index + 2:4d}: 0100007F:1F90 0100007F:{0xC351 + index:04X} 08 00000000:00000002"
            " 00:00000000 00000000  1000        0 0 1 0000000000000000 100 0 0 10 0")
    path = tmp_path / "tcp"
    path.write_text(HEADER + "\n".join(lines) + "\n", encoding="ascii")
    rows = cw.parse_proc_net_tcp(str(path))
    proc = tmp_path / "proc"
    pid = proc / "77"
    (pid / "fd").mkdir(parents=True)
    (pid / "comm").write_text("worker\n", encoding="utf-8")
    os.symlink("socket:[2222]", pid / "fd" / "9")
    report = cw.diagnose(rows, port=0x1F90, proc_root=str(proc))
    assert report["verdict"] == "mixed"
    assert len(report["owned"]) == 1
    assert report["owned"][0]["owners"] == [(77, "worker", 9)]
    assert len(report["unowned"]) == 50
    assert all(entry["accept_queue"] for entry in report["unowned"])
    assert "visible owner" in report["note"]


def test_parse_live_proc_smoke():
    rows = cw.parse_proc_net_tcp()
    assert isinstance(rows, list)
    for row in rows[:20]:
        assert row.state in cw.STATE_NAMES.values()
        assert 0 <= row.local_port <= 65535
