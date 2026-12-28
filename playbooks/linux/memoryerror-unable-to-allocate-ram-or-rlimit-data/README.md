# MemoryError: Unable to allocate 2.00 GiB — RAM or RLIMIT_DATA?

One MemoryError line read through 24 ceiling cells (6 limit profiles x 4 allocators), 15
boundary cells, 16 message shapes and 9 raised cells, five runs each on one Linux host, plus the
`memscope.py` module that turns the line into an exact byte count and a gate.

Article: <https://techbobby.com/memoryerror-unable-to-allocate-ram-or-rlimit-data/?v=5>

## Short answer

- **The ceiling moves with `RLIMIT_DATA`, not with the RAM.** A bytearray's largest whole MiB
  went 2,042 -> 1,018 -> 506 -> 250 MiB as the limit went 2,048 -> 1,024 -> 512 -> 256 MiB,
  with the same 4,023,792 kB (3,929 MiB) of RAM throughout. `RLIMIT_AS` caps the same
  allocations from virtual size: 1,008 and 496 MiB at 1,024 and 512 MiB. `RLIMIT_RSS` at 64 MiB
  refused nothing: a touched 512 MiB bytearray succeeded with VmRSS at 521 MiB (5 of 5 runs).
- **The limit counts address space, not resident pages.** `np.zeros` of 1 GiB left VmData at
  1,192 MiB while VmRSS was 24 MiB; after touching every page VmRSS was 1,048 MiB and VmData
  stayed 1,192 MiB. `np.zeros` is lazy (calloc) and `np.ones` is not: 256 MiB took 0.047 ms
  against 18.689 ms.
- **Importing numpy spends 161 MiB of the limit before any array exists** (VmData 5 -> 166 MiB,
  VmSize 15 -> 217 MiB). `/proc/self/maps` shows 161,100 kB of anonymous rw-p growth with one
  128 MiB mapping; `OPENBLAS_NUM_THREADS=1` removes it (VmData 46 MiB, gap 41 MiB) and lifts the
  `np.zeros` ceiling under `RLIMIT_DATA` 512 MiB from 345 to 465 MiB. The thread pool is about
  120 of the 161 MiB; the remaining 41 MiB is not the thread count. `np.zeros` therefore stops
  161 MiB lower than a bytearray of the same profile.
- **An anonymous `MAP_PRIVATE` mapping raises `OSError: [Errno 12] Cannot allocate memory`, not
  `MemoryError`**, under `RLIMIT_DATA` 512 MiB while the same call with `MAP_SHARED` succeeds:
  since Linux 4.7 `is_data_mapping(flags)` is `(flags & (VM_WRITE | VM_SHARED | VM_STACK)) ==
  VM_WRITE`, so a shared mapping is not charged to `RLIMIT_DATA` at all.
- **The built-in `MemoryError` from `bytes()`, `bytearray()`, a list or a str carries no message
  and args 0.** numpy's error is `_ArrayMemoryError` in `numpy._core._exceptions`
  (`type(e).__name__` reads `MemoryError` because `_display_as_base` rewrites `__name__` only;
  the qualname stays), stores `shape` and `dtype`, and prints
  `Unable to allocate <size> for an array with shape <shape> and data type <dtype>` from
  `__str__`.
- **The size text is rounded; the exact byte count is `shape x itemsize`.** numpy prints binary
  prefixes with three significant figures and a trailing dot from 100 to 999, so 160,000,000 and
  160,400,000 bytes both read `153. MiB`. `memscope.py` computes the exact bytes from shape and
  dtype (16 dtype names numpy 2.5.4 prints on x86-64 Linux, `float128` = `np.longdouble` at 16
  bytes, `object` = 8-byte pointers).
- **`overcommit_memory 0` does not enforce `CommitLimit`.** `CommitLimit` read 1,964 MiB (50%
  of 3,929 MiB of RAM, 0 MiB of swap), yet a bytearray of 2,042 MiB succeeded under
  `RLIMIT_DATA` 2,048 MiB in 5 of 5 runs and 2,043 MiB raised `MemoryError` in 5 of 5. In mode 0
  `__vm_enough_memory()` in `mm/util.c` refuses only a single request larger than
  `totalram_pages() + total_swap_pages`; mode 2 compares `vm_committed_as` with
  `vm_commit_limit()` less the reserves. Modes 1 and 2 were not run.
- **The one dtype step down halves the request**: `float64` to `float32` turns the 2.00 GiB that
  raised `MemoryError` (exit 1) into 1.00 GiB that runs (exit 0, `1073741824 float32 1.0`). It
  keeps 23 mantissa bits: relative step 1.19e-7, 0.1 stored as 0.1000000015, integers above
  16,777,216 round. When the halved request still does not fit the binding ceiling, block the
  shape (`sandbox/block_total.py`) or use `np.memmap`.

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    32 passed in 3.46s

Linux x86-64 with `/proc`, CPython 3.12 and numpy 2.5.4; `requirements.txt` pins numpy 2.5.4
and pytest 8.3.4. The 32 checks are 30 replay tests and 2 live tests. Replay reads the 14 JSON
records under `results/`, verifies the 32 quotations in `sources/` (17 documentation passages
and 15 source line ranges, `downloads.json` carries their SHA-256), runs `memscope.py` and its
CLI in child interpreters, runs the two quick-fix scripts (in a child whose RLIMIT_DATA is set to
2 GiB, the article host's limit, so the before script fails on a runner whose limit is unlimited)
and `block_total.py`. Live
(`tests/test_live.py`) re-searches three ceiling cells in fresh child processes (bytearray under
RLIMIT_DATA 512 MiB, `np.zeros` under the same limit with `OPENBLAS_NUM_THREADS=1`, mmap
`MAP_PRIVATE` under RLIMIT_AS 512 MiB) and re-runs four boundary cells in forked children (mmap
private 512 MiB, mmap shared 512 MiB, `RLIMIT_RSS` 64 MiB with 512 MiB touched, `np.ones`
float32 1 GiB). Those live checks assert the rule (ceiling one whole MiB below the limit minus
the process footprint; the recorded class and module of the first failing MiB) so they hold on
another Linux runner. The probes under `probes/` are the harness that produced the records and
are not run in CI; `00_download_sources.py` fetched the saved pages and source lines.

## Read a MemoryError you already have

`sandbox/memscope.py` is one file with no imports outside the standard library.

- `size_to_string(num_bytes)` repeats numpy's formatting (binary units, three significant
  figures, trailing dot from 100 to 999).
- `parse_message(text)` reads `Unable to allocate <size> for an array with shape <shape> and
  data type <dtype>`, strips a traceback prefix, parses the shape with `ast.literal_eval` and
  returns `printed_bytes` (from the rounded size) beside `nbytes` (shape x itemsize). Two
  `Unable to allocate` sentences in one text (a chained traceback) raise `ValueError`; so do an
  unknown dtype (`int128`, `complex256`), a unit-tagged name such as `datetime64[ns]`, a shape
  that is not a tuple of non-negative integers, and an empty string.
- `estimate(shape, dtype)` multiplies shape by itemsize; `classify(line)` sorts a line into
  `numpy-array`, `builtin`, `os-enomem`, `killed` or `other`.
- `gate(nbytes, ceiling_bytes, dtype)` returns `below-ceiling` (at or under the ceiling),
  `halve-dtype` (the next smaller dtype of the family fits), `chunk-or-memmap` (otherwise) or
  `not-a-memory-error` when the line is not a memory error. `complex64`, `float16`, `bool`,
  `object`, `int8` and `uint8` have no half-size dtype and go to `chunk-or-memmap`.
- `explain(text, ceiling_mib=None)` adds kind, message and one action line; without a ceiling
  the gate is `set-ceiling`. The ceiling is whatever the caller measured (`VmData` against
  `RLIMIT_DATA`, `VmSize` against `RLIMIT_AS`); the module reads no limits itself.

    $ python3 sandbox/memscope.py
    numpy-array: gate halve-dtype - a half-size dtype of the same family fits the request: float64 to float32, complex128 to complex64, int64 to int32; check the precision you need first
    builtin: gate set-ceiling - pass the limit that binds (RLIMIT_DATA, RLIMIT_AS or the cgroup limit in MiB) to choose the fix; a built-in MemoryError carries no size
    os-enomem: gate not-a-memory-error - this is not a Python MemoryError: an OSError errno 12 or a SIGKILL (exit 137) takes a different path and a different fix
    killed: gate not-a-memory-error - this is not a Python MemoryError: an OSError errno 12 or a SIGKILL (exit 137) takes a different path and a different fix

    $ python3 sandbox/memscope.py --text "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type float64" --ceiling-mib 1881
    numpy-array: gate halve-dtype - a half-size dtype of the same family fits the request: ...

    $ python3 sandbox/memscope.py --json --exit-code 137
    {"kind": "killed", "message": "exit 137", "shape": null, "dtype": null, "requested_bytes": null, "ceiling_bytes": null, "gate": "not-a-memory-error", "action": "..."}

`--text` with `--ceiling-mib` prints one line; `--exit-code` names the kind of a process status;
`--json` prints one dictionary; a malformed message exits 2 with
`memscope: not a shape tuple: '(abc,)'`.

The two limit checks the message cannot answer for you, run against the Python process you are
debugging:

    $ grep -E 'Max data|Max address' /proc/PID/limits
    Max data size             2147483648           2147483648           bytes
    Max address space         unlimited            unlimited            bytes
    $ grep -E 'VmData|VmSize' /proc/PID/status
    VmSize:	   222708 kB
    VmData:	   170316 kB

## Quick fix

Two scripts in `sandbox/`, 8 lines each; line 5 differs (`DTYPE = np.float64` becomes
`DTYPE = np.float32`):

    ROWS, COLS = 16_384, 16_384
    DTYPE = np.float32

    arr = np.ones((ROWS, COLS), dtype=DTYPE)
    print(arr.nbytes, arr.dtype, float(arr[0, 0]))

Before, the script prints nothing and exits 1 with
`numpy._core._exceptions._ArrayMemoryError: Unable to allocate 2.00 GiB for an array with shape
(16384, 16384) and data type float64`; after, it prints `1073741824 float32 1.0` and exits 0;
5 of 5 runs each. `block_total.py` is the second fix when the halved array still does not fit:
it sums a (4096, 4096) float64 matrix in 32 MiB blocks and prints `16777216.0`.

## What it measured

Host: Linux `6.12.123-guest-1.2`, x86-64, 4 CPUs, glibc 2.41, uid 1000, CPython 3.12.16, numpy
2.5.4 (OpenBLAS wheel, default 4 threads), `RLIMIT_DATA` 2,048 MiB soft and hard, `RLIMIT_AS`
and `RLIMIT_RSS` unlimited, `overcommit_memory 0`, `overcommit_ratio 50`, no cgroup `memory.max`.

Ceiling in whole MiB (largest whole MiB that succeeded, 5 runs per cell, identical in 5 of 5):

| Profile (limit) | bytearray | list of zeros | np.zeros float64 | mmap MAP_PRIVATE |
|---|---:|---:|---:|---:|
| inherit (2,048) | 2,042 | 2,042 | 1,881 | 2,042 |
| data_1024 (1,024) | 1,018 | 1,018 | 857 | 1,018 |
| data_512 (512) | 506 | 506 | 345 | 506 |
| data_256 (256) | 250 | 250 | 89 | 250 |
| as_1024 (1,024) | 1,008 | 1,008 | 806 | 1,008 |
| as_512 (512) | 496 | 496 | 294 | 496 |

- **Every cell is one whole MiB below the limit minus the child's own footprint**, and one MiB
  above it raises `MemoryError` (builtins for bytearray and list, `numpy._core._exceptions` for
  `np.zeros`) or `OSError` errno 12 for `mmap_private`.
- **Boundary cells** (15 cells x 5 runs in forked children, VmData / VmSize / VmRSS read while
  the object is alive): `np.zeros` 1 GiB VmRSS 24 MiB, touched 1,048 MiB; bytearray 3 GiB
  MemoryError; `RLIMIT_AS` 4 GiB with a 2.5 GiB bytearray still MemoryError; `RLIMIT_RSS` 64 MiB
  with 512 MiB touched VmRSS 521 MiB (ok); mmap shared 512 MiB ok and private 512 MiB errno 12
  under data_512; `np.ones` float64 2 GiB fails and float32 1 GiB runs (VmRSS 1,048 MiB);
  `np.zeros` 300 MiB ok under data_512 (VmData 468 MiB) and fails under as_512. One cell reads
  4 of 5 (`data_512_mmap_shared_512m`: the same outcome in all five runs, one child's baseline
  VmRSS 1 MiB higher, so `vmrss_delta_mib` is 1, 1, 1, 1, 0).
- **Messages** (16 shape and dtype pairs round-tripped through `memscope.py`, 16 of 16 exact;
  9 real raised cells x 5 runs): 74.5 GiB for 80,000,000,000 bytes, `153. MiB` for 160,000,000
  and 160,400,000 bytes, 1.00 KiB = 1,024 bytes, 8.00 KiB for a 1,024-element float64 shape,
  1.95 KiB for 2,000 bytes. Built-in `MemoryError` message length 0, args 0; numpy args 2
  (shape, dtype), message length 88 for the 2 GiB cell; `mmap_private_3gib` OSError errno 12,
  `mmap_shared_3gib` ok.
- **Timing** (6 cells x 5 sessions x 5 runs = 150 values, 256 MiB): `np.zeros` 0.047 ms (0.017
  to 0.136), `np.ones` 18.689 ms (18.166 to 20.517), `np.zeros` + fill 18.552 ms (18.254 to
  19.251), bytearray 65.699 ms (63.831 to 114.512), mmap private 0.004 ms (0.003 to 0.006);
  the failed 74.5 GiB request 2.2 us (2.2 to 5.5), folded as a microbenchmark. Why bytearray is
  slower than `np.ones`, which also writes every byte, was not investigated.
- **Import maps** (3 settings x 5 fresh children, read before and after `import numpy`):
  default VmData 5 -> 166 MiB, VmSize 15 -> 217 MiB, 44 -> 158 mappings, 161,100 kB anonymous
  rw-p growth with one 128 MiB mapping; `OPENBLAS_NUM_THREADS=1` VmData 46 MiB, VmSize 97 MiB,
  ceiling 465 MiB; `=4` matches the default. `16_fork_delta.json`: forked from a pytest
  interpreter the same cells read 8 to 12 MiB higher (VmRSS 32 against 24 MiB).
- **overcommit** (mode 0, 5 runs): MemTotal 3,929 MiB, SwapTotal 0 MiB, CommitLimit 1,964 MiB
  (equals MemTotal x overcommit_ratio 50 / 100 + SwapTotal), Committed_AS 1,380 MiB; a
  bytearray of 2,042 MiB succeeded under `RLIMIT_DATA` 2,048 MiB in 5 of 5 runs and 2,043 MiB
  raised `MemoryError` in 5 of 5 — above CommitLimit, below RAM plus swap. Modes 1 and 2 were
  not run.
- `results/` holds the 14 probe records (`01_host`, `02_ceiling`, `03_messages`, `04_boundary`,
  `06_sources`, `07_module`, `08_quickfix`, `10_snippets`, `12_timing`, `14_import_maps`,
  `15_float32`, `16_fork_delta`, `17_checks`, `18_overcommit`); `sources/` holds the 17
  documentation passages (Python 3.12 docs, getrlimit(2), Linux 6.12 overcommit-accounting.rst)
  and 15 source line ranges (CPython 3.12.16, numpy 2.5.4, Linux 6.12) — 32 verified
  quotations.

## What it cannot tell you

- One host, one kernel (6.12.123), one CPython patch level (3.12.16) and one numpy wheel
  (2.5.4 with its bundled OpenBLAS, four threads). Not measured: cgroup v2 `memory.max`, swap,
  `overcommit_memory` 1 and 2, Windows or macOS, 32-bit builds, musl, jemalloc or mimalloc,
  numpy before 2.5, another kernel patch level, a real OOM kill, Kubernetes limits.
- The 161 MiB import gap is this wheel at its default. About 120 of it is the OpenBLAS thread
  pool; the 41 MiB that remain with one thread were not attributed further.
- `memscope.py` trusts the ceiling the caller passes: a wrong `VmData` or limit gives a wrong
  gate. It reads one English numpy message per call and 16 dtype names; anything else raises
  `ValueError`.
- The timing figures are medians of 25 values per cell on an idle VM, not a benchmark.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages,
CPython, numpy and Linux source extracts under `sources/` are third-party material kept for
quotation checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
