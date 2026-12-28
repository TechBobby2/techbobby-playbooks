"""Allocate a float array on the host whose RLIMIT_DATA is 2 GiB."""
import numpy as np

ROWS, COLS = 16_384, 16_384
DTYPE = np.float32

arr = np.ones((ROWS, COLS), dtype=DTYPE)
print(arr.nbytes, arr.dtype, float(arr[0, 0]))
