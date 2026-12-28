import numpy as np

def block_total(rows: int, cols: int, block_rows: int = 1024) -> float:
    total = 0.0
    for start in range(0, rows, block_rows):
        stop = min(start + block_rows, rows)
        total += float(np.ones((stop - start, cols), dtype=np.float64).sum())
    return total

if __name__ == "__main__":
    print(block_total(4096, 4096))
