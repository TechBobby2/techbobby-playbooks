"""Lookup timing detail: cached imports, negative lookups, fresh entry names, a second name.

    python3 probes/13_lookup_extra.py   # 8 measurements x 7 runs -> results/13_lookup_extra.json

The first timing probe (06_timing.py) timed the first import of one name behind 0/100/1,000
missing entries. These rows add what that probe did not measure: an import answered by
sys.modules, a name that does not exist (is the miss cached?), the same count of missing
entries under fresh directory names per run, and a second real module behind the same list.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import statistics
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "13_lookup_extra.json"
RUNS = 7
PY = sys.executable
WORK = C.SCRATCH / "lookup_extra"
MODS = WORK / "mods"
EMPTY = WORK / "empty"


def missing_list(count: int, tag: str = "path") -> str:
    return "[" + ",".join(f"'/nonexistent/{tag}/{i}'" for i in range(count)) + "]"


def code_with_missing(body: str, count: int, fresh: bool = False) -> str:
    tag = "lk" + "{run}"
    return (
        "import sys, time\n"
        f"sys.path[0:0] = {missing_list(count, tag)} + [{str(MODS)!r}]\n"
        + body
    )


def measurement_codes() -> list[tuple[str, str, str]]:
    """(name, what, code-template where {run} is replaced by the run index)."""
    return [
        ("repeat_sys_modules_0",
         "second import tiny in the same process (sys.modules hit), 0 missing entries",
         code_with_missing("import tiny\nt = time.perf_counter()\nimport tiny\n"
                           "print((time.perf_counter() - t) * 1000)\n", 0)),
        ("repeat_sys_modules_1000",
         "second import tiny after the first import scanned 1,000 missing entries",
         code_with_missing("import tiny\nt = time.perf_counter()\nimport tiny\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
        ("importlib_repeat_1000",
         "importlib.import_module('tiny') again, 1,000 missing entries on sys.path",
         code_with_missing("import importlib\nimport tiny\nt = time.perf_counter()\n"
                           "importlib.import_module('tiny')\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
        ("negative_lookup_1000",
         "import of a name that does not exist, 1,000 missing entries ahead of the module dir",
         code_with_missing("t = time.perf_counter()\n"
                           "try:\n    import nosuch_xyz\nexcept ImportError:\n    pass\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
        ("real_after_negative_1000",
         "import tiny right after that failed name, same 1,000 missing entries",
         code_with_missing("try:\n    import nosuch_xyz\nexcept ImportError:\n    pass\n"
                           "t = time.perf_counter()\nimport tiny\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
        ("distinct_entries_100",
         "fresh missing directory names per run (lk{run}/path0..99), 100 entries",
         code_with_missing("t = time.perf_counter()\nimport tiny\n"
                           "print((time.perf_counter() - t) * 1000)\n", 100)),
        ("distinct_entries_1000",
         "fresh missing directory names per run (lk{run}/path0..999), 1,000 entries",
         code_with_missing("t = time.perf_counter()\nimport tiny\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
        ("second_name_1000",
         "a second real module (tiny2) behind the same 1,000 entries after tiny imported",
         code_with_missing("import tiny\nt = time.perf_counter()\nimport tiny2\n"
                           "print((time.perf_counter() - t) * 1000)\n", 1000)),
    ]


def measure(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3),
            "max": round(max(values), 3), "values": [round(v, 3) for v in values],
            "runs": len(values)}


def in_process_ms(code: str) -> float:
    done = subprocess.run([PY, "-c", code], cwd=str(EMPTY), capture_output=True, text=True,
                          timeout=60,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                               "LANG": "C.UTF-8"})
    if done.returncode != 0:
        raise SystemExit(f"child failed: {done.stderr[-400:]}")
    return float(done.stdout.strip().splitlines()[-1])


def importer_cache_probe() -> dict:
    code = (
        "import sys, json\n"
        f"missing = {missing_list(1000)}\n"
        f"sys.path[0:0] = missing + [{str(MODS)!r}]\n"
        "try:\n    import nosuch_xyz\nexcept ImportError:\n    pass\n"
        "cache = sys.path_importer_cache\n"
        "print(json.dumps({"
        "'missing': len(missing), "
        "'in_cache': sum(1 for p in missing if p in cache), "
        "'cached_none': sum(1 for p in missing if p in cache and cache[p] is None), "
        "'total_entries': len(cache)}))\n")
    done = subprocess.run([PY, "-c", code], cwd=str(EMPTY), capture_output=True, text=True,
                          timeout=60,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                               "LANG": "C.UTF-8"}, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


def main() -> None:
    if WORK.exists():
        shutil.rmtree(WORK)
    MODS.mkdir(parents=True)
    EMPTY.mkdir(parents=True)
    (MODS / "tiny.py").write_text("X = 1\n", encoding="utf-8")
    (MODS / "tiny2.py").write_text("Y = 2\n", encoding="utf-8")
    results = {}
    for name, what, template in measurement_codes():
        values = []
        for run in range(RUNS):
            values.append(in_process_ms(template.replace("{run}", str(run))))
        results[name] = {**measure(values), "what": what}
        print(f"{name:26} median={results[name]['median']:8.3f} ms  "
              f"min={results[name]['min']:8.3f}  max={results[name]['max']:8.3f}")
    cache_info = importer_cache_probe()
    print("path_importer_cache after one missed name:", cache_info)
    payload = {
        "meta": {"runs": RUNS, "python": sys.version.split()[0],
                 "tiny_bytes": (MODS / "tiny.py").stat().st_size,
                 "tiny2_bytes": (MODS / "tiny2.py").stat().st_size,
                 "missing_entries": [0, 100, 1000],
                 "distinct_prefix": "/nonexistent/lk{run}/path{i} (fresh names for each run)",
                 "path_importer_cache": cache_info,
                 "unit": "milliseconds",
                 "timing": "time.perf_counter() around the statement inside the child",
                 "note": "local directories only; a network filesystem was not measured"},
        "measurements": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", OUT.name)


if __name__ == "__main__":
    main()
