"""Why did the TLS 1.3 client send alert 42 in the clear?

The TLS 1.3 hostname-mismatch cell of the matrix recorded a seven-byte plaintext alert
(42) sent by the client. This probe repeats that cell twice, five runs each: once with
Python's default SSLContext, which leaves OpenSSL's middlebox-compatibility option on,
and once with ssl.OP_ENABLE_MIDDLEBOX_COMPAT cleared. The cleared context keeps the
same client certificate verification failure, but sends the alert as a type 23 record.

    python3 probes/05_middlebox.py      # writes results/05_middlebox.json
"""
from __future__ import annotations

import json
import pathlib
import ssl
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tlsharness as h  # noqa: E402

OUT = h.RESULTS / "05_middlebox.json"
RUNS = 5
HOSTNAME = "wrong.example"


def run_variant(clear_option: bool) -> dict:
    runs = []
    for _ in range(RUNS):
        server = h.server_ctx()
        client = h.client_ctx()
        if clear_option:
            client.options &= ~ssl.OP_ENABLE_MIDDLEBOX_COMPAT
        option_set = bool(client.options & ssl.OP_ENABLE_MIDDLEBOX_COMPAT)
        run = h.run_tls(server=server, client=client, server_hostname=HOSTNAME)
        c2s = run["tap"]["client_to_server"]
        last = c2s[-1] if c2s else None
        alert = run["tap"].get("client_alert")
        runs.append({
            "client_reason": (run.get("client_exc") or {}).get("reason"),
            "server_reason": (run.get("server_exc") or {}).get("reason"),
            "client_handshake_ok": run.get("client_handshake") == "ok",
            "client_alert": alert,
            "client_to_server_types": [record["type"] for record in c2s],
            "client_to_server_record_count": len(c2s),
            "client_last_record": ({"type": last["type"], "length": last["length"],
                                    "raw_len": last["raw_len"]} if last else None),
            "option_set": option_set,
        })
    return summarize(runs)


def summarize(runs: list[dict]) -> dict:
    alerts = [run["client_alert"] for run in runs]
    present = [alert for alert in alerts if alert]
    client_reasons = [run["client_reason"] for run in runs]
    server_reasons = [run["server_reason"] for run in runs]
    last_types = [run["client_last_record"]["type"] for run in runs]
    last_lengths = [run["client_last_record"]["length"] for run in runs]
    last_raws = [run["client_last_record"]["raw_len"] for run in runs]
    first_alert = present[0] if present else None
    return {
        "runs": runs,
        "summary": {
            "runs": len(runs),
            "option_set": runs[0]["option_set"],
            "client_reason": client_reasons[0],
            "client_reason_consistent": len(set(client_reasons)) == 1,
            "server_reason": server_reasons[0],
            "server_reason_consistent": len(set(server_reasons)) == 1,
            "client_handshake_ok_runs": sum(1 for run in runs if run["client_handshake_ok"]),
            "client_alert_runs": len(present),
            "client_alert_number": first_alert["description"] if first_alert else None,
            "client_alert_hex": first_alert["hex"] if first_alert else None,
            "client_alert_record_len": first_alert["record_length"] if first_alert else 0,
            "client_alert_consistent": len({json.dumps(alert, sort_keys=True)
                                            for alert in alerts}) == 1,
            "client_last_record_type": last_types[0],
            "client_last_record_type_consistent": len(set(last_types)) == 1,
            "client_last_record_length": last_lengths[0],
            "client_last_record_length_consistent": len(set(last_lengths)) == 1,
            "client_last_record_raw_len": last_raws[0],
            "client_last_record_raw_len_consistent": len(set(last_raws)) == 1,
        },
    }


def main() -> None:
    default_context = h.client_ctx()
    record = {
        "runs_per_variant": RUNS,
        "hostname": HOSTNAME,
        "option": "ssl.OP_ENABLE_MIDDLEBOX_COMPAT",
        "default_context_option_set": bool(default_context.options
                                           & ssl.OP_ENABLE_MIDDLEBOX_COMPAT),
        "variants": {
            "default": run_variant(clear_option=False),
            "cleared": run_variant(clear_option=True),
        },
    }
    h.write_result("05_middlebox.json", record)
    for name, variant in record["variants"].items():
        row = variant["summary"]
        print(f"{name:8s} option_set={row['option_set']} alert_runs={row['client_alert_runs']}/{RUNS} "
              f"alert_len={row['client_alert_record_len']} last_type={row['client_last_record_type']} "
              f"last_len={row['client_last_record_length']} "
              f"client={row['client_reason']} server={row['server_reason']}")


if __name__ == "__main__":
    main()
