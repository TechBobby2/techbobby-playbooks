"""Exercise sandbox/eperm.py: decode, parse_status, explain() on measured errors, and the CLI.

    python3 probes/07_module.py    # writes results/07_module.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

from common import RESULTS, ROOT, save

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import eperm  # noqa: E402 - after sandbox/ is on the path

STATUS_PATH = pathlib.Path("/proc/self/status")
STATUS_TEXT = STATUS_PATH.read_text(encoding="utf-8")


def granted_status(status_text: str, capability: str) -> tuple[str, str]:
    """This process's status text with the one capability bit set in CapEff."""
    bit = 1 << eperm.CAPABILITIES.index(capability)
    mask = f"{bit:016x}"
    lines = []
    for line in status_text.splitlines():
        lines.append(f"CapEff:\t{mask}" if line.startswith("CapEff:") else line)
    return "\n".join(lines) + "\n", mask


def run_cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "eperm.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True)
    return {"args": args, "stdout": done.stdout.strip(), "stderr": done.stderr.strip(),
            "returncode": done.returncode}


def main() -> None:
    host = json.loads((RESULTS / "01_host.json").read_text())
    eff = host["status"]["cap_eff"]
    bnd = host["status"]["cap_bnd"]

    raw_socket = OSError(1, "Operation not permitted")
    granted_text, granted_mask = granted_status(STATUS_TEXT, "CAP_NET_RAW")
    examples = {
        "raw_socket": eperm.explain(raw_socket, "CAP_NET_RAW", STATUS_TEXT),
        "xattr_trusted": eperm.explain(OSError(1, "Operation not permitted"), "CAP_SYS_ADMIN",
                                       STATUS_TEXT),
        "kill_pid1": eperm.explain(OSError(1, "Operation not permitted"), context="uid"),
        "open_mode_0000": eperm.explain(OSError(13, "Permission denied")),
        "bind_port_80": eperm.explain(OSError(13, "Permission denied"), "CAP_NET_BIND_SERVICE",
                                      STATUS_TEXT),
        "setpriority_neg5": eperm.explain(OSError(13, "Permission denied"), "CAP_SYS_NICE",
                                          STATUS_TEXT),
        "icmp_dgram": eperm.explain(OSError(13, "Permission denied"), context="ping"),
        "io_uring_setup": eperm.explain(OSError(38, "Function not implemented")),
        "chmod_readonly": eperm.explain(OSError(30, "Read-only file system: '/etc/resolv.conf'")),
        "raw_socket_granted": eperm.explain(raw_socket, "CAP_NET_RAW", granted_text),
    }
    status = eperm.parse_status(STATUS_TEXT)
    cli_plain = run_cli([])
    cli_text = run_cli(["--text", "[Errno 1] Operation not permitted", "--cap", "CAP_NET_RAW",
                        "--status", "/proc/self/status"])
    cli_json = run_cli(["--json", "--text", "[Errno 13] Permission denied"])
    cli_uid = run_cli(["--json", "--text", "[Errno 1] Operation not permitted",
                       "--context", "uid"])
    cli_port = run_cli(["--json", "--text", "[Errno 13] Permission denied", "--cap",
                        "CAP_NET_BIND_SERVICE", "--status", "/proc/self/status"])

    bad_text = None
    try:
        eperm.from_text("Operation not permitted")
    except ValueError as exc:
        bad_text = str(exc)

    payload = {
        "constants": {"capabilities": len(eperm.CAPABILITIES), "gates": len(eperm.GATES),
                      "samples": len(eperm.SAMPLES)},
        "decode": {"cap_bnd_count": len(eperm.decode(bnd)),
                   "cap_eff_count": len(eperm.decode(eff)),
                   "cap_net_raw_in_eff": eperm.has_capability(eff, "CAP_NET_RAW"),
                   "cap_net_raw_in_bnd": eperm.has_capability(bnd, "CAP_NET_RAW"),
                   "cap_bpf_bit": eperm.CAPABILITIES.index("CAP_BPF"),
                   "cap_checkpoint_bit": eperm.CAPABILITIES.index("CAP_CHECKPOINT_RESTORE")},
        "parse_status": {
            "uid": status["uid"], "cap_eff": status["cap_eff"], "cap_bnd": status["cap_bnd"],
            "cap_eff_count": len(status["cap_eff_names"]),
            "cap_bnd_count": len(status["cap_bnd_names"]),
            "seccomp": status["seccomp"], "seccomp_filters": status["seccomp_filters"],
            "no_new_privs": status["no_new_privs"]},
        "explains": examples,
        "granted_status": {"capability": "CAP_NET_RAW", "cap_eff": granted_mask,
                           "has_bit": eperm.has_capability(granted_mask, "CAP_NET_RAW")},
        "cli": {"plain": cli_plain, "text": cli_text, "json": cli_json, "uid": cli_uid,
                "port": cli_port},
        "bad_text_error": bad_text,
    }
    save("07_module.json", payload)
    for name, record in examples.items():
        print(f"{name:16s} gate={record['gate']:24s} cap={record['required_capability']} "
              f"bounding={record.get('capability_in_bounding')} "
              f"effective={record.get('capability_in_effective')}")
    print("plain cli:", cli_plain["stdout"].splitlines()[:1])
    print("text cli:", cli_text["stdout"])
    print("json cli:", cli_json["stdout"])
    print("uid cli:", cli_uid["stdout"])
    print("port cli:", cli_port["stdout"])


if __name__ == "__main__":
    main()
