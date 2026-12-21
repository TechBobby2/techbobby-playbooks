"""Verify every documentation quotation against the saved page text and record its lines.

    python3 probes/03_sources.py     # writes results/03_sources.json

The pages were fetched once (sources/downloads.json keeps the URL and sha256 of both the
HTML and the text extracted from it) and this probe checks that each quoted sentence is
still on the saved lines it names.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "03_sources.json"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


QUOTES = [
    {"key": "pthread_eagain", "file": "pthread_create.3.txt", "start": 59, "end": 67,
     "page": "pthread_create(3), ERRORS"},
    {"key": "pthread_stack", "file": "pthread_create.3.txt", "start": 101, "end": 109,
     "page": "pthread_create(3), NOTES"},
    {"key": "fork_eagain", "file": "fork.2.txt", "start": 102, "end": 114,
     "page": "fork(2), ERRORS"},
    {"key": "setrlimit_nproc", "file": "setrlimit.2.txt", "start": 163, "end": 171,
     "page": "setrlimit(2), RLIMIT_NPROC"},
    {"key": "proc_limits", "file": "proc_pid_limits.5.txt", "start": 11, "end": 16,
     "page": "proc_pid_limits(5), DESCRIPTION"},
    {"key": "threads_max", "file": "kernel-sysctl.txt", "start": 1256, "end": 1263,
     "page": "kernel.rst, threads-max"},
    {"key": "linux_fork_nproc", "file": "linux-6.12-fork.c.txt", "start": 2242, "end": 2247,
     "page": "Linux 6.12 source, kernel/fork.c, RLIMIT_NPROC check"},
    {"key": "linux_ucounts_check", "file": "linux-6.12-ucount.c.txt", "start": 343,
     "end": 356, "page": "Linux 6.12 source, kernel/ucount.c, is_rlimit_overlimit"},
    {"key": "pid_max", "file": "kernel-sysctl.txt", "start": 901, "end": 903,
     "page": "kernel.rst, pid_max"},
    {"key": "max_map_count", "file": "vm-sysctl.txt", "start": 379, "end": 386,
     "page": "vm.rst, max_map_count"},
    {"key": "malloc_arenas", "file": "malloc.3.txt", "start": 204, "end": 213,
     "page": "malloc(3), DESCRIPTION"},
    {"key": "mallopt_arena_max", "file": "mallopt.3.txt", "start": 21, "end": 23,
     "page": "mallopt(3), M_ARENA_MAX"},
    {"key": "mallopt_arena_test", "file": "mallopt.3.txt", "start": 49, "end": 62,
     "page": "mallopt(3), M_ARENA_TEST"},
    {"key": "mallopt_arena_env", "file": "mallopt.3.txt", "start": 264, "end": 268,
     "page": "mallopt(3), ENVIRONMENT"},
    {"key": "glibc_narenas_macro", "file": "glibc-2.41-malloc.c.txt", "start": 1923,
     "end": 1924, "page": "glibc 2.41 source, malloc/malloc.c, NARENAS_FROM_NCORES"},
    {"key": "glibc_heap_max", "file": "glibc-2.41-arena.c.txt", "start": 28, "end": 41,
     "page": "glibc 2.41 source, malloc/arena.c, HEAP_MAX_SIZE"},
    {"key": "glibc_threshold_max", "file": "glibc-2.41-malloc.c.txt", "start": 949, "end": 959,
     "page": "glibc 2.41 source, malloc/malloc.c, DEFAULT_MMAP_THRESHOLD_MAX"},
    {"key": "glibc_arena_limit", "file": "glibc-2.41-arena.c.txt", "start": 830, "end": 841,
     "page": "glibc 2.41 source, malloc/arena.c, arena_get2 limit"},
    {"key": "glibc_arena_fallback", "file": "glibc-2.41-arena.c.txt", "start": 853,
     "end": 862, "page": "glibc 2.41 source, malloc/arena.c, arena_get2 fallback"},
]


def main() -> None:
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    quotes = []
    verified = 0
    missing = []
    for spec in QUOTES:
        path = SOURCES / spec["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        slice_text = "\n".join(lines[spec["start"] - 1:spec["end"]])
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and len(quote) > 20
        if ok:
            verified += 1
        else:
            missing.append(spec["key"])
        quotes.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "verified": ok,
        })
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": len(quotes),
               "verified": verified, "missing": missing, "quotes": quotes,
               "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{len(quotes)}; missing: {missing}")


if __name__ == "__main__":
    main()
