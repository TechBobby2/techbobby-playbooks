"""The message family: what numpy prints for a shape and dtype, and what Python raises itself.

    python3 probes/03_messages.py    # writes results/03_messages.json
"""
from __future__ import annotations

import math
import sys

from common import SANDBOX, save, run_isolated

if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))

import numpy as np                                                     # noqa: E402
import numpy._core._exceptions as np_exc                               # noqa: E402
import memscope                                                        # noqa: E402

AUTO_CASES = [
    ("huge_2d_f64", (100000, 100000), "float64"),
    ("sq_32768_f64", (32768, 32768), "float64"),
    ("sq_16384_f64", (16384, 16384), "float64"),
    ("sq_1024_f64", (1024, 1024), "float64"),
    ("sq_512_f32", (512, 512), "float32"),
    ("small_10x10_i64", (10, 10), "int64"),
    ("one_kib_u8", (1, 1024), "uint8"),
    ("two_kib_f16", (1000,), "float16"),
    ("zero_shape_f64", (0, 10), "float64"),
    ("three_bool", (3,), "bool"),
    ("complex_2x2x2", (2, 2, 2), "complex128"),
    ("sq_1024_f16", (1024, 1024), "float16"),
    ("one_kib_f64", (1024,), "float64"),
    ("dot_mib_153", (20_000_000,), "float64"),
    ("dot_mib_999", (1047527424,), "uint8"),
    ("one_gib_u8", (1073741824,), "uint8"),
]

CHILD_CASES = {
    "np_zeros_2gib": "import numpy as np\nnp.zeros((16384, 16384), dtype=np.float64)",
    "np_ones_2gib": "import numpy as np\nnp.ones((16384, 16384), dtype=np.float64)",
    "np_empty_2gib": "import numpy as np\nnp.empty((16384, 16384), dtype=np.float64)",
    "builtin_bytes_3gib": "bytes(3 * 1024 ** 3)",
    "builtin_bytearray_3gib": "bytearray(3 * 1024 ** 3)",
    "builtin_list_3gib": "[0] * (3 * 1024 ** 3 // 8)",
    "builtin_str_3gib": "'x' * (3 * 1024 ** 3)",
    "mmap_private_3gib": ("import mmap\nmmap.mmap(-1, 3 * 1024 ** 3, flags=mmap.MAP_PRIVATE, "
                          "prot=mmap.PROT_READ | mmap.PROT_WRITE)"),
    "mmap_shared_3gib": "import mmap\nmm = mmap.mmap(-1, 3 * 1024 ** 3)\nmm.close()",
}
REPEATS = 5


def run_snippet(code: str) -> dict:
    scope: dict = {}
    try:
        exec(compile(code, "<cell>", "exec"), scope)
        return {"ok": True}
    except BaseException as exc:                                       # noqa: BLE001
        cls = type(exc)
        return {
            "ok": False,
            "class": cls.__name__,
            "qualname": getattr(cls, "__qualname__", cls.__name__),
            "module": cls.__module__,
            "message": " ".join(str(exc).split()),
            "message_length": len(str(exc)),
            "args_len": len(exc.args),
            "errno": exc.errno if isinstance(getattr(exc, "errno", None), int) else None,
            "is_memory_error": isinstance(exc, MemoryError),
            "is_builtin_class": cls is MemoryError,
            "shape": list(getattr(exc, "shape", [])) or None,
            "dtype": str(getattr(exc, "dtype", "")) or None,
            "total_size": getattr(exc, "_total_size", None),
        }


def main() -> None:
    auto = {}
    for key, shape, dtype in AUTO_CASES:
        exc = np_exc._ArrayMemoryError(shape, np.dtype(dtype))
        nbytes = math.prod(shape) * np.dtype(dtype).itemsize
        text = str(exc)
        parsed = memscope.parse_message(text)
        auto[key] = {
            "shape": list(shape), "dtype": dtype, "nbytes": nbytes,
            "total_size": exc._total_size, "message": text,
            "size_string": text.split("Unable to allocate ", 1)[1].split(" for an array")[0],
            "size_to_string_matches": memscope.size_to_string(nbytes)
            == exc._size_to_string(nbytes),
            "parsed_shape": list(parsed["shape"]), "parsed_dtype": parsed["dtype"],
            "parsed_printed_bytes": parsed["printed_bytes"],
            "parsed_number": parsed["number"], "parsed_unit": parsed["unit"],
            "size_round_trips": memscope.size_to_string(parsed["printed_bytes"])
            == text.split("Unable to allocate ", 1)[1].split(" for an array")[0],
            "estimate_matches": memscope.estimate(shape, dtype) == nbytes,
        }
        print(f"{key:<16} {text}")

    raised = {}
    for key, code in CHILD_CASES.items():
        rows = [run_isolated(lambda code=code: run_snippet(code))["result"]
                for _ in range(REPEATS)]
        first = rows[0]
        identical = sum(1 for row in rows if row == first)
        raised[key] = {"runs": REPEATS, "identical_runs": identical, **first}
        print(f"{key:<24} {first.get('class')} {first.get('module')} "
              f"{first.get('message', '')[:70]!r} identical {identical}/{REPEATS}")

    payload = {
        "meta": {"auto_cases": len(AUTO_CASES), "raised_cases": len(CHILD_CASES),
                 "runs_each": REPEATS, "numpy": np.__version__},
        "auto": auto, "raised": raised,
    }
    save("03_messages.json", payload)
    print("auto cases:", len(auto), "raised cases:", len(raised))


if __name__ == "__main__":
    main()
