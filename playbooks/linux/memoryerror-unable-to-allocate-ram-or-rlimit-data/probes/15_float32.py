"""What the float64 to float32 step costs in precision.

    python3 probes/15_float32.py    # writes results/15_float32.json
"""
from __future__ import annotations

import json

import numpy as np

from common import save


def main() -> None:
    f32 = np.finfo(np.float32)
    f64 = np.finfo(np.float64)
    eps32 = float(f32.eps)
    eps64 = float(f64.eps)
    # Every integer up to 2**(nmant + 1) is exact in binary32; the next one is not.
    exact_int_max = int(2 ** (f32.nmant + 1))
    assert float(np.float32(exact_int_max)) == exact_int_max
    assert float(np.float32(exact_int_max + 1)) == exact_int_max
    examples = {
        "one_tenth": {"input": "0.1", "float32": float(np.float32(0.1)),
                      "float64": float(0.1)},
        "pi": {"input": "pi", "float32": float(np.float32(np.pi)), "float64": float(np.pi)},
        "one_plus_half_ulp": {"float32": float(np.float32(1.0 + eps32 / 2)),
                              "float64": float(1.0 + eps32 / 2)},
        "int_16777217": {"input": exact_int_max + 1,
                         "stored": int(np.float32(exact_int_max + 1)),
                         "exact_integer_max": exact_int_max},
        "int_100000001": {"input": 100000001, "stored": int(np.float32(100000001))},
    }
    for row in examples.values():
        if "stored" in row or "float64" not in row:
            continue
        row["relative_error"] = abs(row["float32"] - row["float64"]) / abs(row["float64"])
    payload = {
        "float32": {"eps": eps32, "nmant": int(f32.nmant), "precision_digits": int(f32.precision),
                    "max_relative_rounding": eps32 / 2,
                    "exact_integer_max": exact_int_max},
        "float64": {"eps": eps64, "nmant": int(f64.nmant), "precision_digits": int(f64.precision)},
        "examples": examples,
        "array": {"shape": [16384, 16384], "float64_bytes": 16384 * 16384 * 8,
                  "float32_bytes": 16384 * 16384 * 4},
    }
    save("15_float32.json", payload)
    print(json.dumps(payload, indent=1))


if __name__ == "__main__":
    main()
