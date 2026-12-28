"""memscope.py - read a MemoryError line, name the limit and the next change.

Standard library only: it never imports numpy. The message numpy prints is rebuilt from
shape and dtype here, so the tool can run where the allocation just failed.

Scope
    One numpy message in its English form per call: "Unable to allocate <size> for an
    array with shape <shape> and data type <dtype>". DTYPES carries the itemsize of 16
    dtype names that numpy 2.5 prints on x86-64 Linux: bool, int8/16/32/64,
    uint8/16/32/64, float16/32/64, float128 (np.longdouble reports its name as float128
    there), complex64/128 and object (8-byte pointers on 64-bit CPython; the estimate is
    the pointer buffer only, not the Python objects it points to). Any other dtype
    (int128, complex256) or a unit-tagged name such as datetime64[ns], a shape that is not
    a tuple of non-negative integers (negative, bool, empty tuple) or text without that
    sentence raises ValueError. Text holding two "Unable to allocate"
    sentences (a chained traceback) is rejected too: pass one line. HALF names the next
    smaller dtype of each family; gate() returns halve-dtype only when that smaller dtype
    exists and the halved request fits, so complex64, float16, bool and object fall to
    chunk-or-memmap. classify() matches English keywords only (exit 137, errno 12,
    MemoryError, ...). gate() trusts the ceiling the caller passes; it reads no limits.
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys

UNITS = ("bytes", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB")
STEP = {"bytes": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3,
        "TiB": 1024 ** 4, "PiB": 1024 ** 5, "EiB": 1024 ** 6}
DTYPES = {
    "bool": 1, "int8": 1, "uint8": 1, "int16": 2, "uint16": 2, "float16": 2,
    "int32": 4, "uint32": 4, "float32": 4, "int64": 8, "uint64": 8,
    "float64": 8, "complex64": 8, "complex128": 16, "float128": 16, "object": 8,
}
HALF = {
    "float128": "float64", "float64": "float32", "float32": "float16",
    "int64": "int32", "int32": "int16", "int16": "int8",
    "uint64": "uint32", "uint32": "uint16", "uint16": "uint8",
    "complex128": "complex64",
}
KINDS = ("numpy-array", "builtin", "os-enomem", "killed", "other")
GATES = {
    "below-ceiling": (
        "the request fits under the ceiling you passed: look elsewhere (fragmentation, a "
        "second process, or a smaller RLIMIT_AS inside the same child)"),
    "halve-dtype": (
        "a half-size dtype of the same family fits the request: float64 to float32, "
        "complex128 to complex64, int64 to int32; check the precision you need first"),
    "chunk-or-memmap": (
        "no dtype step fits: compute in row blocks or open np.memmap instead of allocating "
        "the whole shape"),
    "set-ceiling": (
        "pass the limit that binds (RLIMIT_DATA, RLIMIT_AS or the cgroup limit in MiB) to "
        "choose the fix; a built-in MemoryError carries no size"),
    "not-a-memory-error": (
        "this is not a Python MemoryError: an OSError errno 12 or a SIGKILL (exit 137) "
        "takes a different path and a different fix"),
}
SAMPLES = (
    ("Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type "
     "float64", 1881, None),
    ("MemoryError", None, None),
    ("OSError: [Errno 12] Cannot allocate memory", None, None),
    ("Killed (exit 137)", None, 137),
)
MESSAGE_RE = re.compile(
    r"^Unable to allocate (?P<number>\d+(?:\.\d*)?) (?P<unit>bytes|KiB|MiB|GiB|TiB|PiB|EiB) "
    r"for an array with shape (?P<shape>\(.*\)) and data type (?P<dtype>[A-Za-z0-9_]+)$")


def size_to_string(num_bytes: int) -> str:
    """Bytes to the binary-prefix string numpy prints (3 significant figures)."""
    unit_i = max(num_bytes.bit_length() - 1, 1) // 10
    unit_val = 1 << (unit_i * 10)
    n_units = num_bytes / unit_val
    if round(n_units) == 1024:
        unit_i += 1
        n_units /= 1024
    if unit_i >= len(UNITS):
        new_unit_i = len(UNITS) - 1
        n_units *= 1 << ((unit_i - new_unit_i) * 10)
        unit_i = new_unit_i
    unit_name = UNITS[unit_i]
    if unit_i == 0:
        return f"{n_units:.0f} {unit_name}"
    if round(n_units) < 1000:
        return f"{n_units:#.3g} {unit_name}"
    return f"{n_units:#.0f} {unit_name}"


def parse_shape(text: str) -> tuple[int, ...]:
    try:
        value = ast.literal_eval(text)
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"not a shape tuple: {text!r}") from exc
    if not isinstance(value, tuple) or not value:
        raise ValueError(f"not a shape tuple: {text!r}")
    if not all(isinstance(item, int) and not isinstance(item, bool) and item >= 0
               for item in value):
        raise ValueError(f"a shape holds non-negative integers only: {text!r}")
    return value


def estimate(shape, dtype: str) -> int:
    if dtype not in DTYPES:
        raise ValueError(f"unknown dtype {dtype!r}; add its itemsize to DTYPES")
    return math.prod(shape) * DTYPES[dtype]


def parse_message(text: str) -> dict:
    line = " ".join(text.split())
    count = line.count("Unable to allocate ")
    if count > 1:
        raise ValueError(f"{count} numpy messages in one text; pass a single line")
    if count == 1:
        line = line[line.index("Unable to allocate "):]
    match = MESSAGE_RE.match(line)
    if match is None:
        raise ValueError(f"not a numpy MemoryError message: {text!r}")
    shape = parse_shape(match.group("shape"))
    dtype = match.group("dtype")
    number = float(match.group("number"))
    unit = match.group("unit")
    return {
        "shape": shape, "dtype": dtype, "number": number, "unit": unit,
        "printed_bytes": int(round(number * STEP[unit])),
        "nbytes": estimate(shape, dtype),
        "printed": f"{match.group('number')} {unit}",
    }


def classify(text: str) -> str:
    line = " ".join(str(text).split()).lower()
    if "exit 137" in line or "exit -9" in line or "killed" in line or "signal 9" in line:
        return "killed"
    if "errno 12" in line or "cannot allocate memory" in line or "enomem" in line:
        return "os-enomem"
    if "unable to allocate" in line and "for an array with shape" in line:
        return "numpy-array"
    if "memoryerror" in line:
        return "builtin"
    return "other"


def gate(requested_bytes: int, ceiling_bytes: int, dtype: str = "float64") -> str:
    if requested_bytes <= ceiling_bytes:
        return "below-ceiling"
    half = HALF.get(dtype)
    if half is not None and requested_bytes // DTYPES[dtype] * DTYPES[half] <= ceiling_bytes:
        return "halve-dtype"
    return "chunk-or-memmap"


def explain(text: str = "", ceiling_mib: float | None = None,
            exit_code: int | None = None) -> dict:
    message = " ".join(str(text).split())
    if exit_code is not None and not message:
        message = f"exit {exit_code}"
        kind = "killed" if exit_code in (137, -9) else "other"
    else:
        kind = classify(message)
        if exit_code is not None and exit_code in (137, -9):
            kind = "killed"
    record = {"kind": kind, "message": message[:200], "shape": None, "dtype": None,
              "requested_bytes": None, "ceiling_bytes": None, "gate": "not-a-memory-error",
              "action": GATES["not-a-memory-error"]}
    if kind == "numpy-array":
        parsed = parse_message(message)
        record.update({"shape": list(parsed["shape"]), "dtype": parsed["dtype"],
                       "requested_bytes": parsed["nbytes"],
                       "printed": parsed["printed"]})
        if ceiling_mib is not None:
            ceiling = int(ceiling_mib * 1024 ** 2)
            record["ceiling_bytes"] = ceiling
            record["gate"] = gate(parsed["nbytes"], ceiling, parsed["dtype"])
            record["action"] = GATES[record["gate"]]
        else:
            record["gate"] = "set-ceiling"
            record["action"] = GATES["set-ceiling"]
    elif kind == "builtin":
        record["gate"] = "set-ceiling"
        record["action"] = GATES["set-ceiling"]
    return record


def line(record: dict) -> str:
    return f"{record['kind']}: gate {record['gate']} - {record['action']}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Name the limit behind a MemoryError line.")
    parser.add_argument("--text", default="")
    parser.add_argument("--ceiling-mib", type=float, default=None)
    parser.add_argument("--exit-code", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.text and args.exit_code is None:
        try:
            for text, ceiling, exit_code in SAMPLES:
                print(line(explain(text, ceiling, exit_code)))
        except ValueError as exc:
            print(f"memscope: {exc}", file=sys.stderr)
            return 2
        return 0
    try:
        record = explain(args.text, args.ceiling_mib, args.exit_code)
    except ValueError as exc:
        print(f"memscope: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(record, ensure_ascii=False))
    else:
        print(line(record))
    return 0


if __name__ == "__main__":
    sys.exit(main())
