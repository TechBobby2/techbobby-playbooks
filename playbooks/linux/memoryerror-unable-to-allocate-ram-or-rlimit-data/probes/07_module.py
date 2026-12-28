"""Exercise memscope.py against the recorded messages and save what each call returned.

    python3 probes/07_module.py    # writes results/07_module.json
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import ROOT, SANDBOX, save

if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))

import memscope                                                        # noqa: E402

MESSAGES = json.loads((ROOT / "results" / "03_messages.json").read_text(encoding="utf-8"))

EXPLAIN_CASES = {
    "two_gib_at_1881": ("Unable to allocate 2.00 GiB for an array with shape (16384, 16384) "
                        "and data type float64", 1881.0, None),
    "two_gib_at_345": ("Unable to allocate 2.00 GiB for an array with shape (16384, 16384) "
                       "and data type float64", 345.0, None),
    "two_gib_no_ceiling": ("Unable to allocate 2.00 GiB for an array with shape (16384, "
                           "16384) and data type float64", None, None),
    "eight_mib_at_1881": ("Unable to allocate 8.00 MiB for an array with shape (1024, 1024) "
                          "and data type float64", 1881.0, None),
    "huge_at_1881": ("Unable to allocate 74.5 GiB for an array with shape (100000, 100000) "
                     "and data type float64", 1881.0, None),
    "huge_at_345": ("Unable to allocate 74.5 GiB for an array with shape (100000, 100000) "
                    "and data type float64", 345.0, None),
    "builtin_empty": ("MemoryError", None, None),
    "os_enomem": ("OSError: [Errno 12] Cannot allocate memory", None, None),
    "killed_137": ("", None, 137),
    "other": ("hello", None, None),
}

CLI_CASES = {
    "plain": ([], None),
    "text": (["--text", "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) "
              "and data type float64", "--ceiling-mib", "1881"], None),
    "json": (["--json", "--text", "Unable to allocate 74.5 GiB for an array with shape "
              "(100000, 100000) and data type float64", "--ceiling-mib", "1881"], None),
    "exit": (["--json", "--exit-code", "137"], None),
    "bad": (["--text", "Unable to allocate 2.00 GiB for an array with shape (abc,) and data "
             "type float64"], 2),
}

EDGE_CASES = {
    "negative_shape": "Unable to allocate 2.00 GiB for an array with shape (-16384, 16384) "
                      "and data type float64",
    "bool_shape": "Unable to allocate 2.00 GiB for an array with shape (True,) and data type "
                  "float64",
    "empty_shape": "Unable to allocate 2.00 GiB for an array with shape () and data type "
                   "float64",
    "zero_shape": "Unable to allocate 0 bytes for an array with shape (0, 0) and data type "
                  "float64",
    "empty_text": "",
    "unknown_dtype": "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) "
                     "and data type int128",
    "float128_dtype": "Unable to allocate 15.3 MiB for an array with shape (1000, 1000) "
                      "and data type float128",
    "object_dtype": "Unable to allocate 7.63 MiB for an array with shape (1000, 1000) "
                    "and data type object",
    "complex64_dtype": "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) "
                       "and data type complex64",
    "two_messages": "Traceback (most recent call last):\n  File \"x.py\", line 1\n"
                    "MemoryError: Unable to allocate 2.00 GiB for an array with shape "
                    "(16384, 16384) and data type float64\n\nDuring handling of the above "
                    "exception, another exception occurred:\n\nTraceback (most recent call "
                    "last):\n  File \"y.py\", line 2\nMemoryError: Unable to allocate 74.5 "
                    "GiB for an array with shape (100000, 100000) and data type float64",
    "traceback_prefix": "Traceback (most recent call last):\n  File \"a.py\", line 3, in "
                        "<module>\n    arr = np.ones((16384, 16384))\nMemoryError: Unable to "
                        "allocate 2.00 GiB for an array with shape (16384, 16384) and data "
                        "type float64\n",
}


def main() -> None:
    auto = MESSAGES["auto"]
    parsed = {}
    roundtrip = []
    for key, record in auto.items():
        row = memscope.parse_message(record["message"])
        printed_ok = memscope.size_to_string(row["printed_bytes"]) == record["size_string"]
        parsed[key] = {
            "shape": list(row["shape"]), "dtype": row["dtype"], "number": row["number"],
            "unit": row["unit"], "printed_bytes": row["printed_bytes"],
            "nbytes": row["nbytes"], "printed": row["printed"],
            "size_to_string": memscope.size_to_string(record["nbytes"]),
            "matches_numpy": memscope.size_to_string(record["nbytes"])
            == record["size_string"],
            "estimate_matches": memscope.estimate(record["shape"], record["dtype"])
            == record["nbytes"],
        }
        roundtrip.append({"key": key, "printed": row["printed"],
                          "round_trip": printed_ok})

    bad_text = "not a MemoryError line"
    try:
        memscope.parse_message(bad_text)
        bad_error = "no error"
    except ValueError as exc:
        bad_error = str(exc)

    explains = {}
    for name, (text, ceiling, exit_code) in EXPLAIN_CASES.items():
        record = memscope.explain(text, ceiling, exit_code)
        explains[name] = {
            "kind": record["kind"], "gate": record["gate"], "action": record["action"],
            "shape": record["shape"], "dtype": record["dtype"],
            "requested_bytes": record["requested_bytes"],
            "ceiling_bytes": record["ceiling_bytes"], "printed": record.get("printed"),
            "message": record["message"],
        }

    cli = {}
    for name, (args, expected_rc) in CLI_CASES.items():
        done = subprocess.run([sys.executable, "memscope.py", *args], cwd=SANDBOX,
                              capture_output=True, text=True, timeout=60)
        cli[name] = {"args": args, "returncode": done.returncode, "stdout": done.stdout.strip(),
                     "stderr": done.stderr.strip(), "expected_returncode": expected_rc}

    edge = {}
    for name, text in EDGE_CASES.items():
        try:
            row = memscope.parse_message(text)
            edge[name] = {"raised": None, "shape": list(row["shape"]), "dtype": row["dtype"],
                          "printed": row["printed"], "printed_bytes": row["printed_bytes"],
                          "nbytes": row["nbytes"],
                          "gate": memscope.explain(text, 345.0)["gate"]}
        except ValueError as exc:
            edge[name] = {"raised": "ValueError", "message": str(exc)}
    classification = {name: memscope.classify(text)
                      for name, text in {"empty": "", "memoryerror": "MemoryError",
                                         "exit_137": "Killed (exit 137)",
                                         "errno_12": "OSError: [Errno 12] Cannot allocate memory",
                                         "numpy": "Unable to allocate 2.00 GiB for an array with "
                                                  "shape (16384, 16384) and data type float64"
                                         }.items()}

    payload = {
        "constants": {"kinds": len(memscope.KINDS), "gates": len(memscope.GATES),
                      "samples": len(memscope.SAMPLES), "units": len(memscope.UNITS),
                      "dtypes": len(memscope.DTYPES)},
        "constants_lists": {"kinds": list(memscope.KINDS), "gates": list(memscope.GATES),
                            "dtypes": list(memscope.DTYPES)},
        "parsed": parsed, "bad_text_error": bad_error,
        "roundtrip": roundtrip,
        "roundtrip_all": all(row["round_trip"] for row in roundtrip),
        "explains": explains, "cli": cli, "edge_cases": edge,
        "classification": classification,
    }
    save("07_module.json", payload)
    print("constants:", payload["constants"], "roundtrip:", payload["roundtrip_all"],
          len(roundtrip))
    for name, row in explains.items():
        print(f"{name:<20} {row['kind']:<12} {row['gate']:<20} {row['requested_bytes']}")
    for name, row in cli.items():
        print(f"cli {name:<6} rc={row['returncode']} {row['stdout'].splitlines()[0][:90] if row['stdout'] else row['stderr'][:90]!r}")


if __name__ == "__main__":
    main()
