"""Dtype names numpy prints, the half-size rule, a printed-size collision and the limit check.

    python3 probes/17_dtypes_and_checks.py    # writes results/17_checks.json
"""
from __future__ import annotations

import math
import subprocess
import sys

from common import SANDBOX, save

if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))

import numpy as np                                                     # noqa: E402
import numpy._core._exceptions as np_exc                               # noqa: E402
import memscope                                                        # noqa: E402

REPEATS = 5
CEILING_MIB = 1881
TWO_GIB = 2 * 1024 ** 3
NUMPY_NAMES = ("bool", "int8", "uint8", "int16", "uint16", "float16", "int32", "uint32",
               "float32", "int64", "uint64", "float64", "float128", "complex64",
               "complex128", "object")
GATE_CASES = (
    ("float64", "halve-dtype"), ("float32", "halve-dtype"), ("float128", "halve-dtype"),
    ("int64", "halve-dtype"), ("uint64", "halve-dtype"), ("complex128", "halve-dtype"),
    ("complex64", "chunk-or-memmap"), ("float16", "chunk-or-memmap"),
    ("bool", "chunk-or-memmap"), ("object", "chunk-or-memmap"),
    ("int8", "chunk-or-memmap"), ("uint8", "chunk-or-memmap"),
)
MESSAGE_DTYPES = ("float128", "object")
COLLISION = (("first", (20_000_000,), "float64"), ("second", (20_050_000,), "float64"))
LIMIT_COMMANDS = ("grep -E 'Max data|Max address' /proc/PID/limits",
                  "grep -E 'VmData|VmSize' /proc/PID/status")
CHILD = ("import numpy as np, os, time\n"
         "print(os.getpid(), flush=True)\n"
         "time.sleep(20)\n")


def size_string(text: str) -> str:
    return text.split("Unable to allocate ", 1)[1].split(" for an array")[0]


def message_record(shape, dtype: str) -> dict:
    exc = np_exc._ArrayMemoryError(shape, np.dtype(dtype))
    text = str(exc)
    parsed = memscope.parse_message(text)
    nbytes = math.prod(shape) * np.dtype(dtype).itemsize
    return {
        "shape": list(shape), "dtype": dtype, "nbytes": nbytes, "message": text,
        "size_string": size_string(text),
        "memscope_size_string": memscope.size_to_string(nbytes),
        "parsed_nbytes": parsed["nbytes"], "parsed_dtype": parsed["dtype"],
        "round_trip": memscope.size_to_string(parsed["printed_bytes"]) == size_string(text),
        "estimate_matches": parsed["nbytes"] == nbytes,
    }


def limits_once() -> dict:
    proc = subprocess.Popen([sys.executable, "-c", CHILD], stdout=subprocess.PIPE, text=True)
    try:
        pid = proc.stdout.readline().strip()
        first = subprocess.run(["grep", "-E", "Max data|Max address", f"/proc/{pid}/limits"],
                               capture_output=True, text=True, timeout=30)
        second = subprocess.run(["grep", "-E", "VmData|VmSize", f"/proc/{pid}/status"],
                                capture_output=True, text=True, timeout=30)
    finally:
        proc.kill()
        proc.wait(timeout=30)
    return {"limits": [line.rstrip() for line in first.stdout.splitlines()],
            "status": [line.rstrip() for line in second.stdout.splitlines()],
            "status_codes": [first.returncode, second.returncode]}


def main() -> None:
    itemsizes = {name: int(np.dtype(name).itemsize) for name in NUMPY_NAMES}
    dtypes = {
        "names": list(NUMPY_NAMES),
        "itemsizes": itemsizes,
        "memscope_sizes": dict(memscope.DTYPES),
        "memscope_count": len(memscope.DTYPES),
        "names_match": (set(NUMPY_NAMES) == set(memscope.DTYPES)
                        and all(memscope.DTYPES[name] == itemsizes[name]
                                for name in NUMPY_NAMES)),
        "longdouble_name": np.dtype(np.longdouble).name,
        "longdouble_itemsize": int(np.dtype(np.longdouble).itemsize),
        "object_itemsize": int(np.dtype(object).itemsize),
        "pointer_bits": int(np.dtype(object).itemsize) * 8,
    }

    messages = {name: message_record((1000, 1000), name) for name in MESSAGE_DTYPES}

    gates = {}
    for dtype, expected in GATE_CASES:
        record = memscope.gate(TWO_GIB, CEILING_MIB * 1024 ** 2, dtype)
        gates[dtype] = {"dtype": dtype, "requested_bytes": TWO_GIB,
                        "ceiling_mib": CEILING_MIB, "gate": record, "expected": expected,
                        "matches": record == expected}

    explains = {}
    for name, shape, dtype in (("complex64", (16384, 16384), "complex64"),
                               ("complex128", (16384, 8192), "complex128")):
        exc = np_exc._ArrayMemoryError(shape, np.dtype(dtype))
        result = memscope.explain(str(exc), float(CEILING_MIB))
        explains[name] = {"message": str(exc), "dtype": dtype, "kind": result["kind"],
                          "gate": result["gate"], "requested_bytes": result["requested_bytes"]}

    collision = {}
    for name, shape, dtype in COLLISION:
        collision[name] = message_record(shape, dtype)
    collision["same_string"] = (collision["first"]["size_string"]
                                == collision["second"]["size_string"])
    collision["same_memscope_string"] = (collision["first"]["memscope_size_string"]
                                         == collision["second"]["memscope_size_string"])

    rows = [limits_once() for _ in range(REPEATS)]

    def identity(row: dict) -> tuple:
        return row["limits"], row["status"], row["status_codes"]

    first_row = rows[0]
    limits_check = {
        "commands": list(LIMIT_COMMANDS), "runs": REPEATS,
        "identical_runs": sum(1 for row in rows if identity(row) == identity(first_row)),
        "limits_lines": first_row["limits"], "status_lines": first_row["status"],
        "status_codes": first_row["status_codes"],
        "child": "import numpy as np (idle child) - python3 -c",
    }

    payload = {
        "meta": {"runs_each": REPEATS, "numpy": np.__version__, "ceiling_mib": CEILING_MIB},
        "dtypes": dtypes, "messages": messages, "gates": gates, "explains": explains,
        "collision": collision, "limits_check": limits_check,
    }
    save("17_checks.json", payload)
    print("dtypes", dtypes["memscope_count"], "match", dtypes["names_match"],
          "longdouble", dtypes["longdouble_name"], dtypes["longdouble_itemsize"],
          "object", dtypes["object_itemsize"])
    for name, row in messages.items():
        print("message", name, row["size_string"], row["nbytes"], row["parsed_nbytes"],
              row["estimate_matches"], row["round_trip"])
    print("gates", {name: row["gate"] for name, row in gates.items()})
    print("explains", {name: row["gate"] for name, row in explains.items()})
    print("collision", collision["first"]["nbytes"], collision["first"]["size_string"],
          collision["second"]["nbytes"], collision["second"]["size_string"],
          collision["same_string"])
    print("limits", limits_check["identical_runs"], "/", REPEATS,
          limits_check["limits_lines"], limits_check["status_lines"])


if __name__ == "__main__":
    main()
