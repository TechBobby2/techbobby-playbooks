"""sandbox/eperm.py: capability decode, status parse, gate selection, explain() and the CLI.

Every test builds its own /proc/<pid>/status text from the recorded shape in
results/01_host.json (uid 1000, CapEff 0, 41 CapBnd bits, Seccomp 2, NoNewPrivs 1), so it
needs no capability, no root and no host that looks like the measurement VM.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import eperm

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"

STATUS = "\n".join([
    "Name:\tpython3",
    "Umask:\t0022",
    "Uid:\t1000\t1000\t1000\t1000",
    "Gid:\t1000\t1000\t1000\t1000",
    "CapInh:\t0000000000000000",
    "CapPrm:\t0000000000000000",
    "CapEff:\t0000000000000000",
    "CapBnd:\t000001ffffffffff",
    "CapAmb:\t0000000000000000",
    "NoNewPrivs:\t1",
    "Seccomp:\t2",
    "Seccomp_filters:\t1",
]) + "\n"


def granted_status(capability: str) -> str:
    """The recorded status text with the one capability bit set in CapEff."""
    mask = f"{1 << eperm.CAPABILITIES.index(capability):016x}"
    return "\n".join(f"CapEff:\t{mask}" if line.startswith("CapEff:") else line
                     for line in STATUS.splitlines()) + "\n"


def without_bounding_status(capability: str) -> str:
    """The recorded status text with the capability cleared from CapBnd as well."""
    bit = eperm.CAPABILITIES.index(capability)
    bnd_line = next(line for line in STATUS.splitlines() if line.startswith("CapBnd:"))
    mask = int(bnd_line.split(":")[1].strip(), 16) & ~(1 << bit)
    return "\n".join(f"CapBnd:\t{mask:016x}" if line.startswith("CapBnd:") else line
                     for line in STATUS.splitlines()) + "\n"


def test_decode_and_has_capability():
    assert len(eperm.CAPABILITIES) == 41
    assert eperm.CAPABILITIES[0] == "CAP_CHOWN"
    assert eperm.CAPABILITIES[-1] == "CAP_CHECKPOINT_RESTORE"
    assert eperm.decode("000001ffffffffff") == list(eperm.CAPABILITIES)
    assert eperm.decode("0000000000000000") == []
    assert eperm.has_capability("000001ffffffffff", "CAP_NET_RAW") is True
    assert eperm.has_capability("0000000000000000", "CAP_NET_RAW") is False
    assert eperm.CAPABILITIES.index("CAP_BPF") == 39
    try:
        eperm.has_capability("0", "CAP_NOPE")
    except KeyError:
        pass
    else:
        raise AssertionError("an unknown capability must raise KeyError")


def test_parse_status_reads_the_recorded_shape():
    status = eperm.parse_status(STATUS)
    assert status["uid"] == 1000
    assert status["cap_eff"] == "0000000000000000"
    assert status["cap_eff_names"] == []
    assert len(status["cap_bnd_names"]) == 41
    assert status["seccomp"] == "2"
    assert status["seccomp_filters"] == "1"
    assert status["no_new_privs"] == "1"


def test_from_text():
    exc = eperm.from_text("[Errno 1] Operation not permitted")
    assert isinstance(exc, OSError) and exc.errno == 1
    exc13 = eperm.from_text("[Errno 13] Permission denied")
    assert exc13.errno == 13
    try:
        eperm.from_text("Operation not permitted")
    except ValueError:
        pass
    else:
        raise AssertionError("a line without [Errno N] must raise ValueError")


def test_gate_and_explain():
    eperm_err = OSError(1, "Operation not permitted")
    assert eperm.gate(eperm_err) == "seccomp-or-capability"
    assert eperm.gate(eperm_err, "CAP_NET_RAW") == "capability"
    assert eperm.gate(eperm_err, context="uid") == "uid-or-capability"
    assert eperm.gate(OSError(13, "Permission denied")) == "mode-bits"
    assert eperm.gate(OSError(13, "Permission denied"), "CAP_NET_BIND_SERVICE") == "privileged-port"
    assert eperm.gate(OSError(13, "Permission denied"), context="port") == "privileged-port"
    assert eperm.gate(OSError(13, "Permission denied"), "CAP_SYS_NICE") == "nice-value"
    assert eperm.gate(OSError(13, "Permission denied"), context="nice") == "nice-value"
    assert eperm.gate(OSError(13, "Permission denied"), context="ping") == "ping-group"
    assert eperm.gate(OSError(38, "Function not implemented")) == "filter-enosys"
    assert eperm.gate(OSError(30, "Read-only file system")) == "other"

    record = eperm.explain(eperm_err, "CAP_NET_RAW", STATUS)
    assert record["name"] == "EPERM" and record["errno"] == 1
    assert record["gate"] == "capability"
    assert record["capability_in_bounding"] is True
    assert record["capability_in_effective"] is False
    assert "add CAP_NET_RAW" in record["action"]
    assert record["no_new_privs"] == "1"
    assert record["file_capabilities_blocked"] is True
    assert "NoNewPrivs is 1" in record["action"]
    assert eperm.explain(eperm_err, context="uid")["gate"] == "uid-or-capability"
    assert eperm.explain(OSError(13, "Permission denied"))["gate"] == "mode-bits"
    assert eperm.explain(OSError(13, "Permission denied"), "CAP_NET_BIND_SERVICE", STATUS)[
        "gate"] == "privileged-port"
    assert eperm.explain(OSError(38, "Function not implemented"))["gate"] == "filter-enosys"
    assert "no_new_privs" not in eperm.explain(eperm_err, "CAP_NET_RAW")


def test_capability_already_in_capeff_names_other_gates():
    status = granted_status("CAP_NET_RAW")
    record = eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RAW", status)
    assert record["gate"] == "capability"
    assert record["capability_in_bounding"] is True
    assert record["capability_in_effective"] is True
    assert record["capability_already_effective"] is True
    assert "add CAP_NET_RAW" not in record["action"]
    assert "already in CapEff" in record["action"]
    assert "seccomp filter" in record["action"] and "LSM" in record["action"]
    assert "NoNewPrivs is 1" not in record["action"]
    assert "file_capabilities_blocked" not in record
    plain = eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RAW", STATUS)
    assert plain["capability_in_effective"] is False
    assert "add CAP_NET_RAW" in plain["action"]


def test_capability_absent_from_capbnd_needs_a_new_container():
    status = without_bounding_status("CAP_NET_RAW")
    record = eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RAW", status)
    assert record["gate"] == "capability"
    assert record["capability_in_bounding"] is False
    assert record["capability_in_effective"] is False
    assert record["action"].startswith("CAP_NET_RAW is absent from CapBnd")
    assert "new container" in record["action"] and "bounding set" in record["action"]
    assert "not just granting inside this process" in record["action"]
    assert "add CAP_NET_RAW" not in record["action"]
    assert "NoNewPrivs is 1" not in record["action"]
    assert "file_capabilities_blocked" not in record
    present = eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RAW", STATUS)
    assert present["capability_in_bounding"] is True
    assert "add CAP_NET_RAW" in present["action"]


def test_cli_names_other_gates_when_capability_is_already_effective(tmp_path):
    path = tmp_path / "status"
    path.write_text(granted_status("CAP_NET_RAW"), encoding="utf-8")
    done = subprocess.run([sys.executable, "eperm.py", "--json", "--text",
                           "[Errno 1] Operation not permitted", "--cap", "CAP_NET_RAW",
                           "--status", str(path)], cwd=SANDBOX, capture_output=True, text=True)
    assert done.returncode == 0
    record = json.loads(done.stdout)
    assert record["capability_already_effective"] is True
    assert "already in CapEff" in record["action"]


def test_cli_capability_absent_from_capbnd(tmp_path):
    path = tmp_path / "status"
    path.write_text(without_bounding_status("CAP_NET_RAW"), encoding="utf-8")
    done = subprocess.run([sys.executable, "eperm.py", "--json", "--text",
                           "[Errno 1] Operation not permitted", "--cap", "CAP_NET_RAW",
                           "--status", str(path)], cwd=SANDBOX, capture_output=True, text=True)
    assert done.returncode == 0
    record = json.loads(done.stdout)
    assert record["capability_in_bounding"] is False
    assert "absent from CapBnd" in record["action"]


def test_base_exception_and_unknown_capability():
    import asyncio
    cancelled = asyncio.CancelledError()
    assert eperm.gate(cancelled) == "other"
    record = eperm.explain(cancelled)
    assert record["gate"] == "other" and record["errno"] is None
    try:
        eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RO")
    except KeyError:
        pass
    else:
        raise AssertionError("an unknown capability name must raise KeyError")


def test_cli_plain_text_and_json(tmp_path):
    plain = subprocess.run([sys.executable, "eperm.py"], cwd=SANDBOX, capture_output=True,
                           text=True)
    assert plain.returncode == 0
    lines = plain.stdout.strip().splitlines()
    assert lines[0] == "EPERM (1): gate seccomp-or-capability"
    assert lines[1].startswith("EACCES (13): gate mode-bits")
    assert lines[2].startswith("ENOSYS (38): gate filter-enosys")
    assert lines[3].startswith("EROFS (30): gate other")

    path = tmp_path / "status"
    path.write_text(STATUS, encoding="utf-8")
    text = subprocess.run([sys.executable, "eperm.py", "--text",
                           "[Errno 1] Operation not permitted", "--cap", "CAP_NET_RAW",
                           "--status", str(path)], cwd=SANDBOX, capture_output=True, text=True)
    assert text.returncode == 0
    assert text.stdout.startswith("EPERM (1): gate capability - add CAP_NET_RAW")

    payload = subprocess.run([sys.executable, "eperm.py", "--json", "--text",
                              "[Errno 13] Permission denied"], cwd=SANDBOX,
                             capture_output=True, text=True)
    record = json.loads(payload.stdout)
    assert record["gate"] == "mode-bits" and record["errno"] == 13
    assert record["required_capability"] is None
