"""The JSON every probe wrote: counts, messages and the relations the article quotes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
CELLS = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))
CAPS = json.loads((RESULTS / "03_caps.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
TIMING = json.loads((RESULTS / "12_timing.json").read_text(encoding="utf-8"))
SPREAD = json.loads((RESULTS / "14_spread.json").read_text(encoding="utf-8"))
CHMOD = json.loads((RESULTS / "15_chmod.json").read_text(encoding="utf-8"))

EPERM_MESSAGE = "[Errno 1] Operation not permitted"


def test_host_record():
    assert HOST["python"] == "3.12.16"
    assert HOST["uid"] == 1000
    assert HOST["status"]["cap_eff"] == "0000000000000000"
    assert HOST["status"]["cap_bnd"] == "000001ffffffffff"
    assert HOST["status"]["cap_eff_names"] == []
    assert len(HOST["status"]["cap_bnd_names"]) == 41
    assert HOST["status"]["seccomp"] == "2"
    assert HOST["status"]["seccomp_filters"] == "1"
    assert HOST["status"]["no_new_privs"] == "1"
    assert HOST["errno"]["eperm"] == 1 and HOST["errno"]["eacces"] == 13
    assert HOST["setrlimit_python"]["exception"] == "ValueError"
    assert HOST["setrlimit_prlimit_errno"] == 1
    assert HOST["chmod_root_resolv"]["errno"] == 30
    assert HOST["pid1_kill"]["errno"] == 1
    assert HOST["parent_kill"]["ok"] is True
    assert HOST["missing_kill"]["errno"] == 3
    assert HOST["sysctls"]["dmesg_restrict"] == "1"
    assert HOST["sysctls"]["unprivileged_bpf_disabled"] == "1"
    assert HOST["sysctls"]["modules_disabled"] == "1"


def test_cells_meta_and_groups():
    meta = CELLS["meta"]
    assert meta["cells"] == 52 and meta["runs_each"] == 5 and meta["calls"] == 260
    assert meta["groups"] == {"capability": 24, "contrast": 14, "seccomp": 14}
    assert meta["outcomes"] == {"EPERM": 31, "EACCES": 4, "ok": 12, "ENOSYS": 5}
    assert meta["all_identical"] is True
    assert meta["pairs"] == 10
    assert len(CELLS["pairs"]) == 10
    for name, cell in CELLS["cells"].items():
        assert cell["runs"] == 5, name
        assert cell["identical_runs"] == 5, name


def test_capability_cells():
    cells = CELLS["cells"]
    expected = {
        "raw_icmp_socket": "CAP_NET_RAW", "raw_tcp_socket": "CAP_NET_RAW",
        "raw_ip_socket": "CAP_NET_RAW", "sched_fifo": "CAP_SYS_NICE",
        "sched_rr": "CAP_SYS_NICE", "nice_minus_one": "CAP_SYS_NICE",
        "chown_uid_root": "CAP_CHOWN", "chown_gid_root": "CAP_CHOWN",
        "immutable_flag": "CAP_LINUX_IMMUTABLE", "xattr_trusted": "CAP_SYS_ADMIN",
        "unshare_mount_ns": "CAP_SYS_ADMIN", "setns_net": "CAP_SYS_ADMIN",
        "sethostname": "CAP_SYS_ADMIN", "mount_tmpfs": "CAP_SYS_ADMIN",
        "clock_settime": "CAP_SYS_TIME", "ptrace_pid1": "CAP_SYS_PTRACE",
        "mknod_char": "CAP_MKNOD", "chroot_root": "CAP_SYS_CHROOT",
        "prlimit_raise": "CAP_SYS_RESOURCE", "bpf_map_create": "CAP_BPF",
        "klogctl_read_all": "CAP_SYSLOG", "acct_on": "CAP_SYS_PACCT",
        "init_module": "CAP_SYS_MODULE", "delete_module": "CAP_SYS_MODULE",
    }
    capability_cells = {name: cell for name, cell in cells.items()
                        if cell["group"] == "capability"}
    assert len(capability_cells) == 24
    for name, capability in expected.items():
        cell = cells[name]
        assert cell["capability"] == capability, name
        assert cell["result"] == "EPERM", name
        assert cell["class"] == "PermissionError", name
        assert cell["message"].startswith(EPERM_MESSAGE), name
        assert cell["errno"] == 1, name


def test_contrast_and_seccomp_cells():
    cells = CELLS["cells"]
    assert cells["icmp_dgram"]["result"] == "EACCES"
    assert cells["bind_port_80"]["result"] == "EACCES"
    assert cells["setpriority_neg5"]["result"] == "EACCES"
    assert cells["open_mode_0000"]["result"] == "EACCES"
    assert cells["open_mode_0000"]["gate"] == "mode-bits"
    assert cells["open_mode_0000"]["identical_runs"] == 5
    assert cells["open_mode_0644"]["result"] == "ok"
    assert cells["sched_other"]["result"] == "ok"
    assert cells["chown_self"]["result"] == "ok"
    assert cells["kill_pid1"]["result"] == "EPERM"
    assert cells["kill_parent"]["result"] == "ok"
    assert cells["setpriority_pid1"]["result"] == "EPERM"
    assert cells["setpriority_parent"]["result"] == "ok"
    assert cells["prlimit_lower"]["result"] == "ok"
    assert cells["xattr_user"]["result"] == "ok"
    assert cells["bind_ephemeral"]["result"] == "ok"
    for name in ("ptrace_traceme", "process_vm_readv_self", "userfaultfd", "perf_event_open",
                 "unshare_userns"):
        assert cells[name]["result"] == "EPERM", name
    assert cells["ptrace_pid1"]["gate"] == "capability-or-filter"
    assert cells["bpf_map_create"]["gate"] == "capability-or-sysctl"
    assert cells["klogctl_read_all"]["gate"] == "capability-or-sysctl"
    assert cells["init_module"]["gate"] == "capability-or-sysctl"
    assert cells["delete_module"]["gate"] == "capability-or-sysctl"
    assert cells["ptrace_traceme"]["gate"] == "filter"
    assert cells["perf_event_open"]["gate"] == "filter-or-sysctl"
    assert cells["unshare_userns"]["gate"] == "filter-or-policy"
    assert cells["userfaultfd"]["gate"] == "sysctl-or-filter"
    for name in ("add_key", "keyctl", "request_key", "io_uring_setup", "clone3"):
        assert cells[name]["result"] == "ENOSYS", name
        assert cells[name]["class"] == "OSError", name
    for name in ("personality_noaddr", "mbind", "set_mempolicy", "get_mempolicy"):
        assert cells[name]["result"] == "ok", name


def test_caps_record():
    assert CAPS["capability_count"] == 41
    assert CAPS["cap_bnd_popcount"] == 41 and CAPS["cap_eff_popcount"] == 0
    assert CAPS["highest_bounding_bit"] == 40
    assert CAPS["referenced_capabilities"] == 17
    assert CAPS["referenced_in_bounding"] == 17
    assert CAPS["referenced_in_effective"] == 0
    for row in CAPS["rows"]:
        assert row["in_bounding"] is True and row["in_effective"] is False, row["capability"]
    cells = {row["capability"]: row["cells"] for row in CAPS["rows"]}
    assert cells["CAP_SYSLOG"] == "klogctl_read_all (CAP_SYSLOG or dmesg_restrict = 0)"
    assert cells["CAP_BPF"] == ("bpf_map_create (refused while unprivileged_bpf_disabled = 1 "
                                "when CAP_BPF is absent)")
    assert cells["CAP_SYS_MODULE"] == ("init_module, delete_module (modules_disabled = 1 "
                                       "refuses them even with CAP_SYS_MODULE)")


def test_module_record():
    assert MODULE["constants"] == {"capabilities": 41, "gates": 9, "samples": 4}
    assert MODULE["decode"]["cap_bnd_count"] == 41
    assert MODULE["decode"]["cap_eff_count"] == 0
    assert MODULE["explains"]["raw_socket"]["gate"] == "capability"
    assert MODULE["explains"]["raw_socket"]["capability_in_bounding"] is True
    assert MODULE["explains"]["raw_socket"]["capability_in_effective"] is False
    assert MODULE["explains"]["kill_pid1"]["gate"] == "uid-or-capability"
    assert MODULE["explains"]["open_mode_0000"]["gate"] == "mode-bits"
    assert MODULE["explains"]["bind_port_80"]["gate"] == "privileged-port"
    assert MODULE["explains"]["setpriority_neg5"]["gate"] == "nice-value"
    assert MODULE["explains"]["icmp_dgram"]["gate"] == "ping-group"
    assert MODULE["explains"]["raw_socket"]["no_new_privs"] == "1"
    assert MODULE["explains"]["raw_socket"]["file_capabilities_blocked"] is True
    assert "NoNewPrivs is 1" in MODULE["explains"]["raw_socket"]["action"]
    assert MODULE["explains"]["io_uring_setup"]["gate"] == "filter-enosys"
    assert MODULE["explains"]["chmod_readonly"]["gate"] == "other"
    granted = MODULE["explains"]["raw_socket_granted"]
    assert granted["gate"] == "capability"
    assert granted["capability_in_effective"] is True
    assert granted["capability_already_effective"] is True
    assert "add CAP_NET_RAW" not in granted["action"]
    assert "seccomp filter" in granted["action"]
    assert MODULE["granted_status"] == {"capability": "CAP_NET_RAW",
                                        "cap_eff": "0000000000002000", "has_bit": True}
    assert MODULE["explains"]["io_uring_setup"]["action"].startswith("ENOSYS: likely a seccomp filter")
    assert MODULE["cli"]["plain"]["returncode"] == 0
    assert MODULE["cli"]["json"]["stdout"].startswith("{")
    assert MODULE["bad_text_error"].startswith("not an [Errno N] message")


def test_timing_and_spread_records():
    assert TIMING["meta"] == {"cells": 10, "sessions": 5, "rounds_each": 9, "runs_total": 450}
    assert TIMING["cells"]["raw_icmp_us"]["outcome"] == "EPERM"
    assert TIMING["cells"]["icmp_dgram_us"]["outcome"] == "EACCES"
    assert TIMING["cells"]["classify_us"]["median_us"] < 10
    assert SPREAD["meta"] == {"cells": 10, "sessions": 5, "runs_each": 5, "runs_total": 250}
    for name, cell in SPREAD["cells"].items():
        assert cell["runs"] == 25, name
        assert cell["min"] <= cell["median"] <= cell["max"], name


def test_sources_record():
    assert SOURCES["total"] == 49 and SOURCES["verified"] == 49
    assert SOURCES["docs_total"] == 17 and SOURCES["source_total"] == 32
    assert SOURCES["missing"] == []


def test_chmod_nonowner_record():
    chosen = CHMOD["chosen"]
    assert CHMOD["measured"] == "yes"
    assert chosen["uid"] == 0 and chosen["errno"] == 1 and chosen["errno_name"] == "EPERM"
    assert chosen["class"] == "PermissionError"
    assert chosen["runs"] == 5 and chosen["identical_runs"] == 5
    assert chosen["mode_unchanged"] is True
    assert chosen["fstype"] == "tmpfs" and "rw" in chosen["options"].split(",")
    assert CHMOD["resolv_conf"]["errno_name"] == "EROFS"
    assert any(root["dir"] == "/tmp" and root["other_uid_files"] == 0
               for root in CHMOD["roots"] if root.get("exists"))


def test_setrlimit_translation_record():
    record = json.loads((RESULTS / "16_setrlimit.json").read_text(encoding="utf-8"))
    cases = record["cases"]
    assert cases["setrlimit_raise"]["class"] == "ValueError"
    assert cases["setrlimit_raise"]["message"] == "not allowed to raise maximum limit"
    assert cases["setrlimit_raise"]["identical_runs"] == 5
    assert cases["prlimit_raise"]["class"] == "PermissionError"
    assert cases["prlimit_raise"]["errno"] == 1
    assert cases["prlimit_raise"]["identical_runs"] == 5
    assert cases["setrlimit_soft_above_max"]["message"] == "current limit exceeds maximum limit"
    assert cases["setrlimit_lower"]["ok"] is True
    libc = record["libc"]
    assert libc["setrlimit_raise"]["rc"] == -1 and libc["setrlimit_raise"]["errno"] == 1
    assert libc["setrlimit_raise"]["errno_name"] == "EPERM"
    assert libc["prlimit64_raise"]["errno"] == 1
    assert libc["setrlimit_soft_above_max"]["errno"] == 22
    assert libc["setrlimit_soft_above_max"]["errno_name"] == "EINVAL"
    assert all(row["identical_runs"] == 5 for row in libc.values())
    assert record["meta"]["strace"] is None


def test_kernel_config_record():
    record = json.loads((RESULTS / "18_kconfig.json").read_text(encoding="utf-8"))
    assert record["available"] is True and record["source"] == "/proc/config.gz"
    assert record["kernel"] == "6.12.123-guest-1.2"
    assert record["options"]["CONFIG_KEYS"] == "yes"
    assert record["options"]["CONFIG_IO_URING"] == "yes"
    assert record["options"]["CONFIG_SECCOMP_FILTER"] == "yes"
    assert record["all_compiled_in"] is True
    for name in ("add_key", "keyctl", "request_key", "io_uring_setup", "clone3"):
        assert record["candidates"][name]["compiled_in"] is True, name
        assert record["candidates"][name]["symbol_present"] is True, name
        assert record["candidates"][name]["build_exclusion_ruled_out"] is True, name
    assert record["candidates"]["io_uring_setup"]["option"] == "CONFIG_IO_URING"
    assert record["candidates"]["clone3"]["option"] is None
    assert record["candidates"]["clone3"]["state"] == "unconditional"


def test_modebits_record():
    record = json.loads((RESULTS / "17_modebits.json").read_text(encoding="utf-8"))
    assert record["other_uid_files"] == 5 and record["other_uid_0600"] == 0
    assert record["open_mode_0000"]["errno"] == 13 and record["open_mode_0000"]["class"] == "PermissionError"
    assert record["open_mode_0000"]["identical_runs"] == 5
    assert record["open_mode_0644"]["ok"] is True
    assert record["open_mode_0000"]["uid"] == 1000
