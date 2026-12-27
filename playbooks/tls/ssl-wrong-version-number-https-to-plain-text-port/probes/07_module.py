"""Exercise wvn.py: constants, from_text, record_header, gate, explain and the CLI.

    python3 probes/07_module.py    # writes results/07_module.json
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import ROOT, save

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import wvn  # noqa: E402

WRONG = "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
HTTP_REQ = "[SSL: HTTP_REQUEST] http request (_ssl.c:1011)"
PROXY = "[SSL: HTTPS_PROXY_REQUEST] https proxy request (_ssl.c:1011)"
EOF_MSG = "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1011)"
ALERT70 = "[SSL: TLSV1_ALERT_PROTOCOL_VERSION] tlsv1 alert protocol version (_ssl.c:1011)"
ALERT40 = "[SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] ssl/tls alert handshake failure (_ssl.c:1011)"
UNEXPECTED = "[SSL: UNEXPECTED_MESSAGE] unexpected message (_ssl.c:1011)"
TIMEOUT_MSG = "_ssl.c:994: The handshake operation timed out"

AFTER = json.loads((ROOT / "results" / "14_after_first.json").read_text(encoding="utf-8"))
CLIENTS = json.loads((ROOT / "results" / "03_clients.json").read_text(encoding="utf-8"))
CURL_LINE = CLIENTS["cells"]["curl_cli"]["stderr"]
AFTER_CELLS = AFTER["cells"]
LAYER_FAILURE_MSG = AFTER_CELLS["client_after_first_0200"]["message"]
LAYER_FAILURE_FIRST5 = bytes.fromhex(
    AFTER_CELLS["client_after_first_0200"]["payload_first5"].replace(" ", ""))
WRONG_AFTER_FIRST_MSG = AFTER_CELLS["server_alert_0301"]["server"]["message"]
WRONG_AFTER_FIRST_FIRST5 = bytes.fromhex(
    AFTER_CELLS["server_alert_0301"]["client_hello_first5"].replace(" ", ""))

HEADER_INPUTS = {
    "nginx_400": b"HTTP/",
    "ssh_banner": b"SSH-2",
    "get_request": b"GET /",
    "record_0303": b"\x16\x03\x03\x00\x05hello",
    "record_0200": b"\x16\x02\x00\x00\x05hello",
    "four_bytes": b"HTTP",
    "ssl2_hello": b"\x80\x2e\x01\x03\x01",
    "zero_alert": b"\x15\x03\x03\x00\x02",
}

EXPLAINS = [
    ("http_400", WRONG, b"HTTP/"),
    ("ssh_banner", WRONG, b"SSH-2"),
    ("zero_bytes", WRONG, b"\x00\x00\x00\x00\x00"),
    ("get_request", HTTP_REQ, b"GET /"),
    ("connect_request", PROXY, b"CONNE"),
    ("short_http", EOF_MSG, b"HTTP"),
    ("handshake_timeout", None, None),
    ("alert_protocol_version", ALERT70, b"\x15\x03\x03\x00\x02"),
    ("alert_handshake_failure", ALERT40, b"\x15\x03\x03\x00\x02"),
    ("unexpected_message", UNEXPECTED, b"\x16\x03\x03\x00\x05"),
    ("wrong_version_valid_header", WRONG_AFTER_FIRST_MSG, WRONG_AFTER_FIRST_FIRST5),
    ("record_layer_failure", LAYER_FAILURE_MSG, LAYER_FAILURE_FIRST5),
]


def direct_messages() -> list[tuple[str, str]]:
    """Every direct ssl.SSLError message in the records (wrapped library text excluded)."""
    found: set[str] = set()
    greet = json.loads((ROOT / "results" / "02_greetings.json").read_text(encoding="utf-8"))
    for cell in greet["cells"].values():
        if cell.get("message"):
            found.add(cell["message"])
    server = json.loads((ROOT / "results" / "04_server_side.json").read_text(encoding="utf-8"))
    for cell in server["cells"].values():
        for side in ("server", "client"):
            message = (cell.get(side) or {}).get("message")
            if message:
                found.add(message)
    for cell in AFTER_CELLS.values():
        message = (cell.get("server") or {}).get("message") or cell.get("message")
        if message:
            found.add(message)
    return sorted((m, m) for m in found if m.startswith("[SSL"))


def cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "wvn.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=30)
    return {"args": args, "stdout": done.stdout.strip(), "stderr": done.stderr.strip(),
            "returncode": done.returncode}


def main() -> None:
    constants = {
        "content_types": len(wvn.CONTENT_TYPES),
        "record_versions": len(wvn.RECORD_VERSIONS),
        "http_prefixes": len(wvn.HTTP_PREFIXES),
        "gates": len(wvn.GATES),
        "samples": len(wvn.SAMPLES),
    }
    exc = wvn.from_text(WRONG)
    from_text = {"reason": exc.reason, "library": exc.library, "errno": exc.errno,
                 "message": str(exc), "code_line": exc.code_line}
    try:
        wvn.from_text("hello")
    except ValueError as bad:
        bad_text_error = str(bad)
    else:
        bad_text_error = ""
    headers = {name: wvn.record_header(data) for name, data in HEADER_INPUTS.items()}
    explains: dict[str, dict] = {}
    for name, text, first in EXPLAINS:
        if text is None:
            ex: BaseException = TimeoutError(TIMEOUT_MSG)
        else:
            ex = wvn.from_text(text)
        explains[name] = wvn.explain(ex, first)
    timeout_explain = wvn.explain(TimeoutError(TIMEOUT_MSG))
    explains["handshake_timeout"].update(timeout_explain)
    clis = {
        "plain": cli([]),
        "text": cli(["--text", WRONG, "--hex", "48 54 54 50 2f"]),
        "ssh": cli(["--text", WRONG, "--hex", "53 53 48 2d 32"]),
        "json": cli(["--json", "--text", WRONG, "--hex", "485454502f"]),
        "timeout": cli(["--text", TIMEOUT_MSG]),
        "http_request": cli(["--text", HTTP_REQ, "--hex", "474554202f"]),
        "layer_failure": cli(["--text", LAYER_FAILURE_MSG, "--hex", "16 03 03 00 04"]),
        "layer_failure_json": cli(["--json", "--text", LAYER_FAILURE_MSG,
                                   "--hex", "16 03 03 00 04"]),
        "prefixed": cli(["--text", "ssl.SSLError: " + WRONG, "--hex", "48 54 54 50 2f"]),
        "prefixed_layer": cli(["--text", "ssl.SSLError: " + LAYER_FAILURE_MSG,
                               "--hex", "16 03 03 00 04"]),
        "curl": cli(["--text", CURL_LINE, "--hex", "48 54 54 50 2f"]),
        "curl_json": cli(["--json", "--text", CURL_LINE, "--hex", "48 54 54 50 2f"]),
    }
    roundtrip = []
    for message, _same in direct_messages():
        exc = wvn.from_text(message)
        roundtrip.append({"message": message, "reason": exc.reason, "library": exc.library,
                          "code_line": exc.code_line, "round_trip": str(exc) == message})
    layer_only = wvn.from_text(LAYER_FAILURE_MSG)
    payload = {"constants": constants, "from_text": from_text, "bad_text_error": bad_text_error,
               "headers": headers, "explains": explains, "cli": clis,
               "roundtrip": roundtrip,
               "layer_only": {"reason": layer_only.reason, "library": layer_only.library,
                              "code_line": layer_only.code_line,
                              "reason_of": wvn.reason_of(layer_only)}}
    save("07_module.json", payload)
    print("constants", constants)
    print("from_text", from_text, "| bad:", bad_text_error[:60])
    for name, record in explains.items():
        print(f"  {name:30s} gate={record['gate']:24s} reason={record['reason']}")
    for name, record in clis.items():
        print(f"cli {name:12s} rc={record['returncode']} {record['stdout'][:100]!r}")


if __name__ == "__main__":
    main()
