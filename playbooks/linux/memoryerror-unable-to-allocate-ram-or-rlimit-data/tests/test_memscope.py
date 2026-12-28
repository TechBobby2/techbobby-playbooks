"""memscope.py itself: formatting, parsing, gates and the CLI's four samples."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

import memscope

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"


def test_size_to_string_boundaries():
    assert memscope.size_to_string(0) == "0 bytes"
    assert memscope.size_to_string(800) == "800 bytes"
    assert memscope.size_to_string(1023) == "1023 bytes"
    assert memscope.size_to_string(1024) == "1.00 KiB"
    assert memscope.size_to_string(2000) == "1.95 KiB"
    assert memscope.size_to_string(160_000_000) == "153. MiB"
    assert memscope.size_to_string(1_073_741_824) == "1.00 GiB"
    assert memscope.size_to_string(80_000_000_000) == "74.5 GiB"


def test_parse_message_and_estimate():
    text = "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type float64"
    row = memscope.parse_message("numpy._core._exceptions._ArrayMemoryError: " + text)
    assert row["shape"] == (16384, 16384)
    assert row["dtype"] == "float64"
    assert row["nbytes"] == 16384 * 16384 * 8
    assert row["printed"] == "2.00 GiB"
    assert row["unit"] == "GiB"
    single = memscope.parse_message(
        "Unable to allocate 1.95 KiB for an array with shape (1000,) and data type float16")
    assert single["shape"] == (1000,) and single["dtype"] == "float16"
    with pytest.raises(ValueError):
        memscope.parse_message("not a MemoryError line")
    with pytest.raises(ValueError):
        memscope.parse_message(
            "Unable to allocate 2.00 GiB for an array with shape (abc,) and data type float64")
    with pytest.raises(ValueError):
        memscope.estimate((2, 2), "int128")


def test_classify_and_gate():
    assert memscope.classify(
        "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type "
        "float64") == "numpy-array"
    assert memscope.classify("MemoryError") == "builtin"
    assert memscope.classify("OSError: [Errno 12] Cannot allocate memory") == "os-enomem"
    assert memscope.classify("Killed (exit 137)") == "killed"
    assert memscope.classify("hello") == "other"
    two_gib = 2 * 1024 ** 3
    assert memscope.gate(two_gib, 1881 * 1024 ** 2) == "halve-dtype"
    assert memscope.gate(two_gib, 345 * 1024 ** 2) == "chunk-or-memmap"
    assert memscope.gate(8 * 1024 ** 2, 1881 * 1024 ** 2) == "below-ceiling"
    assert memscope.gate(2 * 1024 ** 3, 1024 ** 3 + 1) == "halve-dtype"
    assert memscope.gate(2 * 1024 ** 3, 1024 ** 3 - 1) == "chunk-or-memmap"


def test_explain_records():
    text = ("Unable to allocate 74.5 GiB for an array with shape (100000, 100000) and data "
            "type float64")
    row = memscope.explain(text, 1881.0)
    assert row["kind"] == "numpy-array" and row["gate"] == "chunk-or-memmap"
    assert row["requested_bytes"] == 80_000_000_000
    assert row["ceiling_bytes"] == 1881 * 1024 ** 2
    assert row["shape"] == [100000, 100000]
    killed = memscope.explain("", exit_code=137)
    assert killed["kind"] == "killed" and killed["gate"] == "not-a-memory-error"
    enomem = memscope.explain("OSError: [Errno 12] Cannot allocate memory")
    assert enomem["kind"] == "os-enomem" and enomem["gate"] == "not-a-memory-error"
    builtin = memscope.explain("MemoryError")
    assert builtin["kind"] == "builtin" and builtin["gate"] == "set-ceiling"


def test_cli_outputs():
    done = subprocess.run([sys.executable, "memscope.py"], cwd=SANDBOX, capture_output=True,
                          text=True, timeout=30)
    assert done.returncode == 0
    lines = done.stdout.strip().splitlines()
    assert len(lines) == 4
    assert lines[0].startswith("numpy-array: gate halve-dtype - ")
    answer = subprocess.run(
        [sys.executable, "memscope.py", "--json", "--text",
         "Unable to allocate 74.5 GiB for an array with shape (100000, 100000) and data "
         "type float64", "--ceiling-mib", "1881"],
        cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert answer.returncode == 0
    payload = json.loads(answer.stdout)
    assert payload["gate"] == "chunk-or-memmap" and payload["kind"] == "numpy-array"
    bad = subprocess.run(
        [sys.executable, "memscope.py", "--text",
         "Unable to allocate 2.00 GiB for an array with shape (abc,) and data type float64"],
        cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert bad.returncode == 2 and "not a shape tuple" in bad.stderr


def test_edge_cases_negative_zero_empty_and_unknown_dtype():
    with pytest.raises(ValueError, match="non-negative"):
        memscope.parse_message("Unable to allocate 2.00 GiB for an array with shape "
                               "(-16384, 16384) and data type float64")
    with pytest.raises(ValueError, match="non-negative"):
        memscope.parse_message("Unable to allocate 2.00 GiB for an array with shape "
                               "(True,) and data type float64")
    with pytest.raises(ValueError, match="not a shape tuple"):
        memscope.parse_message("Unable to allocate 2.00 GiB for an array with shape () and "
                               "data type float64")
    with pytest.raises(ValueError, match="not a numpy MemoryError message"):
        memscope.parse_message("")
    with pytest.raises(ValueError, match="unknown dtype"):
        memscope.parse_message("Unable to allocate 2.00 GiB for an array with shape "
                               "(16384, 16384) and data type int128")
    zero = memscope.parse_message("Unable to allocate 0 bytes for an array with shape "
                                  "(0, 0) and data type float64")
    assert zero["shape"] == (0, 0) and zero["nbytes"] == 0 and zero["printed_bytes"] == 0
    assert zero["printed"] == "0 bytes"
    assert memscope.explain("Unable to allocate 0 bytes for an array with shape (0, 0) "
                            "and data type float64", 345.0)["gate"] == "below-ceiling"
    assert memscope.classify("") == "other"


def test_dtype_table_matches_numpy_on_this_platform():
    np = pytest.importorskip("numpy")
    names = ("bool", "int8", "uint8", "int16", "uint16", "float16", "int32", "uint32",
             "float32", "int64", "uint64", "float64", "float128", "complex64",
             "complex128", "object")
    assert set(memscope.DTYPES) == set(names)
    for name in names:
        assert memscope.DTYPES[name] == np.dtype(name).itemsize, name
    if np.dtype(np.longdouble).name == "float128":
        assert memscope.DTYPES["float128"] == np.dtype(np.longdouble).itemsize


def test_float128_and_object_messages_parse():
    np = pytest.importorskip("numpy")
    import numpy._core._exceptions as np_exc

    for dtype in ("float128", "object"):
        text = str(np_exc._ArrayMemoryError((1000, 1000), np.dtype(dtype)))
        row = memscope.parse_message(text)
        assert row["dtype"] == dtype
        assert row["nbytes"] == 1000 * 1000 * np.dtype(dtype).itemsize
    with pytest.raises(ValueError, match="unknown dtype"):
        memscope.estimate((2, 2), "int128")


def test_halve_dtype_needs_a_half_size_dtype():
    ceiling = 1881 * 1024 ** 2
    two_gib = 2 * 1024 ** 3
    for dtype in ("float64", "float32", "float128", "int64", "uint64", "complex128"):
        assert memscope.gate(two_gib, ceiling, dtype) == "halve-dtype", dtype
    for dtype in ("complex64", "float16", "bool", "object", "int8", "uint8"):
        assert memscope.gate(two_gib, ceiling, dtype) == "chunk-or-memmap", dtype
    for dtype, half in memscope.HALF.items():
        assert memscope.DTYPES[half] * 2 == memscope.DTYPES[dtype], dtype
        assert half in memscope.DTYPES, dtype
    for dtype in ("complex64", "float16", "bool", "object", "int8", "uint8"):
        assert dtype not in memscope.HALF, dtype
    msg = ("Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data "
           "type complex64")
    assert memscope.explain(msg, 1881.0)["gate"] == "chunk-or-memmap"
    msg128 = ("Unable to allocate 2.00 GiB for an array with shape (16384, 8192) and data "
              "type complex128")
    assert memscope.explain(msg128, 1881.0)["gate"] == "halve-dtype"


def test_two_messages_and_traceback_prefix():
    first = ("MemoryError: Unable to allocate 2.00 GiB for an array with shape "
             "(16384, 16384) and data type float64")
    second = ("MemoryError: Unable to allocate 74.5 GiB for an array with shape "
              "(100000, 100000) and data type float64")
    chained = ("Traceback (most recent call last):\n  File \"x.py\", line 1\n" + first
               + "\n\nDuring handling of the above exception, another exception occurred:\n\n"
               + "Traceback (most recent call last):\n  File \"y.py\", line 2\n" + second)
    with pytest.raises(ValueError, match="2 numpy messages"):
        memscope.parse_message(chained)
    with pytest.raises(ValueError, match="2 numpy messages"):
        memscope.explain(chained, 1881.0)
    one = ("Traceback (most recent call last):\n  File \"a.py\", line 3, in <module>\n"
           "    arr = np.ones((16384, 16384))\n" + first + "\n")
    row = memscope.parse_message(one)
    assert row["shape"] == (16384, 16384) and row["nbytes"] == 2 * 1024 ** 3
    assert memscope.explain(one, 1881.0)["gate"] == "halve-dtype"
