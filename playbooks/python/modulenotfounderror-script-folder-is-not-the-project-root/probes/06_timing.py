"""Timings: startup flags, bytecode cache states, and what extra sys.path entries cost.

    python3 probes/06_timing.py     # 12 measurements x 7 runs -> results/06_timing.json
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "06_timing.json"
RUNS = 7
WORK = C.SCRATCH / "timing"
BIGDIR = WORK / "big"
EMPTY = WORK / "empty"
VENV = WORK / "venv"
PY = sys.executable
BIG_FUNCS = 3000
MISSING_ENTRIES = (0, 100, 1000)

IMPORT_CODE = ("import time;t=time.perf_counter();import bigmod;"
               "print((time.perf_counter()-t)*1000)")


def build() -> None:
    if WORK.exists():
        shutil.rmtree(WORK)
    BIGDIR.mkdir(parents=True)
    EMPTY.mkdir(parents=True)
    source = "".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(BIG_FUNCS))
    (BIGDIR / "bigmod.py").write_text(source)
    (BIGDIR / "tiny.py").write_text("X = 1\n")
    subprocess.run([PY, "-m", "venv", str(VENV)], check=True, capture_output=True)


def clear_pyc() -> None:
    cache = BIGDIR / "__pycache__"
    if cache.exists():
        shutil.rmtree(cache)


def compile_mode(mode: str) -> None:
    clear_pyc()
    subprocess.run([PY, "-c",
                    "import py_compile, sys; py_compile.compile(sys.argv[1], "
                    "invalidation_mode=getattr(py_compile.PycInvalidationMode, sys.argv[2]))",
                    str(BIGDIR / "bigmod.py"), mode], check=True, capture_output=True)


def pyc_sha() -> str | None:
    cache = BIGDIR / "__pycache__"
    if not cache.exists():
        return None
    found = sorted(cache.glob("bigmod*.pyc"))
    return hashlib.sha256(found[0].read_bytes()).hexdigest() if found else None


def in_process_ms(argv: list[str], cwd: pathlib.Path, env: dict | None = None) -> float:
    done = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                               "LANG": "C.UTF-8", **(env or {})})
    return float(done.stdout.strip().splitlines()[-1])


def wall_ms(argv: list[str], cwd: pathlib.Path) -> float:
    start = time.perf_counter()
    subprocess.run(argv, cwd=str(cwd), capture_output=True,
                   env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                        "LANG": "C.UTF-8"}, timeout=60)
    return (time.perf_counter() - start) * 1000


def measure(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3),
            "max": round(max(values), 3), "values": [round(v, 3) for v in values],
            "runs": len(values)}


def main() -> None:
    build()
    results: dict[str, dict] = {}

    results["startup_plain"] = measure([wall_ms([PY, "-c", "pass"], EMPTY) for _ in range(RUNS)])
    results["startup_no_site"] = measure([wall_ms([PY, "-S", "-c", "pass"], EMPTY)
                                          for _ in range(RUNS)])
    results["startup_isolated"] = measure([wall_ms([PY, "-I", "-c", "pass"], EMPTY)
                                           for _ in range(RUNS)])
    results["startup_venv"] = measure([wall_ms([str(VENV / "bin" / "python"), "-c", "pass"], EMPTY)
                                       for _ in range(RUNS)])

    cold = []
    for _ in range(RUNS):
        clear_pyc()
        cold.append(in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR))
    results["import_cold_source"] = measure(cold)

    clear_pyc()
    in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR)         # warm the cache once
    results["import_warm_pyc"] = measure(
        [in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR) for _ in range(RUNS)])

    # stale: same-size edit with the old mtime restored, timestamp cache still valid
    source = BIGDIR / "bigmod.py"
    stat = source.stat()
    text = source.read_text()
    edited = text.replace("return x + 0\n", "return x + 9\n", 1)
    assert len(edited) == len(text) and edited != text
    sha_before = pyc_sha()
    source.write_text(edited)
    os.utime(source, (stat.st_atime, stat.st_mtime))
    results["import_stale_pyc"] = measure(
        [in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR) for _ in range(RUNS)])
    stale_pyc_unchanged = pyc_sha() == sha_before
    source.write_text(text)
    os.utime(source, (stat.st_atime, stat.st_mtime))

    compile_mode("CHECKED_HASH")
    results["import_checked_hash"] = measure(
        [in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR) for _ in range(RUNS)])
    compile_mode("UNCHECKED_HASH")
    results["import_unchecked_hash"] = measure(
        [in_process_ms([PY, "-c", IMPORT_CODE], BIGDIR) for _ in range(RUNS)])

    bigdir = str(BIGDIR.resolve())
    for entries in MISSING_ENTRIES:
        code = ("import sys,time;sys.path[0:0]=['/nonexistent/path'+str(i) for i in range("
                f"{entries})]+[{bigdir!r}];t=time.perf_counter();import tiny;"
                "print((time.perf_counter()-t)*1000)")
        results[f"lookup_entries_{entries}"] = measure(
            [in_process_ms([PY, "-c", code], EMPTY) for _ in range(RUNS)])

    payload = {
        "meta": {"runs": RUNS, "python": sys.version.split()[0],
                 "bigmod_funcs": BIG_FUNCS,
                 "bigmod_lines": len((BIGDIR / "bigmod.py").read_text().splitlines()),
                 "bigmod_bytes": (BIGDIR / "bigmod.py").stat().st_size,
                 "tiny_bytes": (BIGDIR / "tiny.py").stat().st_size,
                 "missing_entries": list(MISSING_ENTRIES),
                 "stale_pyc_unchanged": stale_pyc_unchanged,
                 "unit": "milliseconds",
                 "import_timing": "time.perf_counter() around import bigmod inside the child",
                 "startup_timing": "time.perf_counter() around subprocess.run in the probe"},
        "measurements": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, row in results.items():
        print(f"{name:24} median={row['median']:8.3f} ms  min={row['min']:8.3f}  max={row['max']:8.3f}")
    print("stale pyc unchanged:", stale_pyc_unchanged,
          "| bigmod", payload["meta"]["bigmod_lines"], "lines",
          payload["meta"]["bigmod_bytes"], "bytes")


if __name__ == "__main__":
    main()
