"""Verify every quotation against the saved pages and the saved source lines.

    python3 probes/06_sources.py    # reads sources/ -> results/06_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "06_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_py_memoryerror", "file": "py_exceptions.txt",
     "page": "Python 3.12 docs — MemoryError",
     "must": "Raised when an operation runs out of memory but the situation may still be "
             "rescued (by deleting some objects). The associated value is a string "
             "indicating what kind of (internal) operation ran out of memory.",
     "quote": "Raised when an operation runs out of memory but the situation may still be "
              "rescued (by deleting some objects). The associated value is a string "
              "indicating what kind of (internal) operation ran out of memory."},
    {"key": "doc_py_memoryerror_malloc", "file": "py_exceptions.txt",
     "page": "Python 3.12 docs — MemoryError, the C malloc() note",
     "must": "Note that because of the underlying memory management architecture (C’s "
             "malloc() function), the interpreter may not always be able to completely "
             "recover from this situation; it nevertheless raises an exception so that a "
             "stack traceback can be printed, in case a run-away program was the cause.",
     "quote": "Note that because of the underlying memory management architecture (C’s "
              "malloc() function), the interpreter may not always be able to completely "
              "recover from this situation; it nevertheless raises an exception so that a "
              "stack traceback can be printed, in case a run-away program was the cause."},
    {"key": "doc_py_resource_limits", "file": "py_resource.txt",
     "page": "Python 3.12 docs — resource, soft and hard limits",
     "must": "Each resource is controlled by a pair of limits: a soft limit and a hard "
             "limit. The soft limit is the current limit, and may be lowered or raised by "
             "a process over time. The soft limit can never exceed the hard limit. The hard "
             "limit can be lowered to any value greater than the soft limit, but not "
             "raised. (Only processes with the effective UID of the super-user can raise a "
             "hard limit.)",
     "quote": "Each resource is controlled by a pair of limits: a soft limit and a hard "
              "limit. The soft limit is the current limit, and may be lowered or raised by "
              "a process over time. The soft limit can never exceed the hard limit. The hard "
              "limit can be lowered to any value greater than the soft limit, but not "
              "raised."},
    {"key": "doc_py_rlimit_data", "file": "py_resource.txt",
     "page": "Python 3.12 docs — resource.RLIMIT_DATA",
     "must": "The maximum size (in bytes) of the process’s heap.",
     "quote": "The maximum size (in bytes) of the process’s heap."},
    {"key": "doc_py_rlimit_as", "file": "py_resource.txt",
     "page": "Python 3.12 docs — resource.RLIMIT_AS",
     "must": "The maximum area (in bytes) of address space which may be taken by the process.",
     "quote": "The maximum area (in bytes) of address space which may be taken by the process."},
    {"key": "doc_py_rlimit_rss", "file": "py_resource.txt",
     "page": "Python 3.12 docs — resource.RLIMIT_RSS",
     "must": "The maximum resident set size that should be made available to the process.",
     "quote": "The maximum resident set size that should be made available to the process."},
    {"key": "doc_py_setrlimit_raise", "file": "py_resource.txt",
     "page": "Python 3.12 docs — resource.setrlimit()",
     "must": "Raises ValueError if an invalid resource is specified, if the new soft limit "
             "exceeds the hard limit, or if a process tries to raise its hard limit.",
     "quote": "Raises ValueError if an invalid resource is specified, if the new soft limit "
              "exceeds the hard limit, or if a process tries to raise its hard limit."},
    {"key": "doc_man_rlimit_as", "file": "man_getrlimit.txt",
     "page": "getrlimit(2) — RLIMIT_AS",
     "must": "This is the maximum size of the process's virtual memory (address space). The "
             "limit is specified in bytes, and is rounded down to the system page size. This "
             "limit affects calls to brk(2), mmap(2), and mremap(2), which fail with the "
             "error ENOMEM upon exceeding this limit.",
     "quote": "This is the maximum size of the process's virtual memory (address space). "
              "The limit is specified in bytes, and is rounded down to the system page "
              "size. This limit affects calls to brk(2), mmap(2), and mremap(2), which fail "
              "with the error ENOMEM upon exceeding this limit."},
    {"key": "doc_man_rlimit_data", "file": "man_getrlimit.txt",
     "page": "getrlimit(2) — RLIMIT_DATA",
     "must": "This limit affects calls to brk(2), sbrk(2), and (since Linux 4.7) mmap(2), "
             "which fail with the error ENOMEM upon encountering the soft limit of this "
             "resource.",
     "quote": "This limit affects calls to brk(2), sbrk(2), and (since Linux 4.7) mmap(2), "
              "which fail with the error ENOMEM upon encountering the soft limit of this "
              "resource."},
    {"key": "doc_man_rlimit_rss", "file": "man_getrlimit.txt",
     "page": "getrlimit(2) — RLIMIT_RSS",
     "must": "This is a limit (in bytes) on the process's resident set (the number of "
             "virtual pages resident in RAM). This limit has effect only in Linux 2.4.x, x "
             "< 30, and there affects only calls to madvise(2) specifying MADV_WILLNEED.",
     "quote": "This is a limit (in bytes) on the process's resident set (the number of "
              "virtual pages resident in RAM). This limit has effect only in Linux 2.4.x, x "
              "< 30, and there affects only calls to madvise(2) specifying MADV_WILLNEED."},
    {"key": "doc_man_soft_hard", "file": "man_getrlimit.txt",
     "page": "getrlimit(2) — soft and hard limits",
     "must": "an unprivileged process may set only its soft limit to a value in the range "
             "from 0 up to the hard limit, and (irreversibly) lower its hard limit.",
     "quote": "an unprivileged process may set only its soft limit to a value in the range "
              "from 0 up to the hard limit, and (irreversibly) lower its hard limit."},
    {"key": "doc_kernel_overcommit_0", "file": "src/Documentation_mm_overcommit-accounting.rst",
     "page": "Linux 6.12, Documentation/mm/overcommit-accounting.rst — mode 0",
     "must": "Heuristic overcommit handling. Obvious overcommits of address space are "
             "refused. Used for a typical system. It ensures a seriously wild allocation "
             "fails while allowing overcommit to reduce swap usage. This is the default.",
     "quote": "Heuristic overcommit handling. Obvious overcommits of address space are "
              "refused. Used for a typical system. It ensures a seriously wild allocation "
              "fails while allowing overcommit to reduce swap usage. This is the default."},
    {"key": "doc_kernel_overcommit_1", "file": "src/Documentation_mm_overcommit-accounting.rst",
     "page": "Linux 6.12, Documentation/mm/overcommit-accounting.rst — mode 1",
     "must": "Always overcommit. Appropriate for some scientific applications. Classic "
             "example is code using sparse arrays and just relying on the virtual memory "
             "consisting almost entirely of zero pages.",
     "quote": "Always overcommit. Appropriate for some scientific applications. Classic "
              "example is code using sparse arrays and just relying on the virtual memory "
              "consisting almost entirely of zero pages."},
    {"key": "doc_kernel_overcommit_2", "file": "src/Documentation_mm_overcommit-accounting.rst",
     "page": "Linux 6.12, Documentation/mm/overcommit-accounting.rst — mode 2",
     "must": "Don't overcommit. The total address space commit for the system is not "
             "permitted to exceed swap + a configurable amount (default is 50%) of physical "
             "RAM. Depending on the amount you use, in most situations this means a process "
             "will not be killed while accessing pages but will receive errors on memory "
             "allocation as appropriate.",
     "quote": "Don't overcommit. The total address space commit for the system is not "
              "permitted to exceed swap + a configurable amount (default is 50%) of physical "
              "RAM. Depending on the amount you use, in most situations this means a process "
              "will not be killed while accessing pages but will receive errors on memory "
              "allocation as appropriate."},
    {"key": "doc_kernel_overcommit_sysctl", "file": "src/Documentation_mm_overcommit-accounting.rst",
     "page": "Linux 6.12, Documentation/mm/overcommit-accounting.rst — vm.overcommit_memory",
     "must": "The overcommit policy is set via the sysctl ``vm.overcommit_memory``.",
     "quote": "The overcommit policy is set via the sysctl vm.overcommit_memory."},
    {"key": "doc_py_anon_mmap", "file": "py_mmap.txt",
     "page": "Python 3.12 docs — mmap, anonymous memory",
     "must": "To map anonymous memory, -1 should be passed as the fileno along with the length.",
     "quote": "To map anonymous memory, -1 should be passed as the fileno along with the length."},
    {"key": "doc_py_mmap_flags", "file": "py_mmap.txt",
     "page": "Python 3.12 docs — mmap, MAP_PRIVATE and MAP_SHARED",
     "must": "MAP_PRIVATE creates a private copy-on-write mapping, so changes to the contents "
             "of the mmap object will be private to this process, and MAP_SHARED creates a "
             "mapping that’s shared with all other processes mapping the same areas of the "
             "file. The default value is MAP_SHARED.",
     "quote": "MAP_PRIVATE creates a private copy-on-write mapping, so changes to the "
              "contents of the mmap object will be private to this process, and MAP_SHARED "
              "creates a mapping that’s shared with all other processes mapping the same "
              "areas of the file. The default value is MAP_SHARED."},
]

SOURCE_QUOTES = [
    {"key": "src_pyerr_nomemory", "file": "src/Python_errors.c", "start": 814, "end": 819,
     "page": "CPython 3.12.16, Python/errors.c, PyErr_NoMemory()",
     "must": "return _PyErr_NoMemory(tstate);"},
    {"key": "src_pyerr_nomemory_impl", "file": "src/Objects_exceptions.c", "start": 3361,
     "end": 3375,
     "page": "CPython 3.12.16, Objects/exceptions.c, _PyErr_NoMemory()",
     "must": "PyObject *err = get_memory_error(0, NULL, NULL);"},
    {"key": "src_memoryerror_freelist", "file": "src/Objects_exceptions.c", "start": 3350,
     "end": 3359,
     "page": "CPython 3.12.16, Objects/exceptions.c, MemoryError_new()",
     "must": "if (type != (PyTypeObject *) PyExc_MemoryError) {"},
    {"key": "src_memoryerror_type", "file": "src/Objects_exceptions.c", "start": 3434,
     "end": 3446,
     "page": "CPython 3.12.16, Objects/exceptions.c, _PyExc_MemoryError",
     "must": "PyDoc_STR(\"Out of memory.\")"},
    {"key": "src_np_display_as_base", "file": "src/numpy__core__exceptions.py", "start": 16,
     "end": 28,
     "page": "numpy 2.5.4, numpy/_core/_exceptions.py, _display_as_base()",
     "must": "cls.__name__ = cls.__base__.__name__"},
    {"key": "src_np_array_error_class", "file": "src/numpy__core__exceptions.py", "start": 108,
     "end": 120,
     "page": "numpy 2.5.4, numpy/_core/_exceptions.py, _ArrayMemoryError",
     "must": "class _ArrayMemoryError(MemoryError):"},
    {"key": "src_np_size_to_string", "file": "src/numpy__core__exceptions.py", "start": 122,
     "end": 157,
     "page": "numpy 2.5.4, numpy/_core/_exceptions.py, _size_to_string()",
     "must": "unit_i = max(num_bytes.bit_length() - 1, 1) // LOG2_STEP"},
    {"key": "src_np_str", "file": "src/numpy__core__exceptions.py", "start": 159, "end": 162,
     "page": "numpy 2.5.4, numpy/_core/_exceptions.py, _ArrayMemoryError.__str__()",
     "must": "Unable to allocate {size_str} for an array with shape"},
    {"key": "src_np_raise", "file": "src/numpy__core_src_multiarray_ctors.c", "start": 569,
     "end": 591,
     "page": "numpy 2.5.4, numpy/_core/src/multiarray/ctors.c, raise_memory_error()",
     "must": "PyErr_SetObject(npy_static_pydata._ArrayMemoryError, exc_value);"},
    {"key": "src_np_data_null", "file": "src/numpy__core_src_multiarray_ctors.c", "start": 833,
     "end": 842,
     "page": "numpy 2.5.4, numpy/_core/src/multiarray/ctors.c, allocation and NULL check",
     "must": "raise_memory_error(fa->nd, fa->dimensions, descr);"},
    {"key": "src_np_calloc", "file": "src/numpy__core_src_multiarray_ctors.c", "start": 801,
     "end": 813,
     "page": "numpy 2.5.4, numpy/_core/src/multiarray/ctors.c, use_calloc",
     "must": "((cflags & _NPY_ARRAY_ZEROED) && (fill_zero_info.func == NULL)));"},
    {"key": "src_kernel_may_expand_vm", "file": "src/mm_mmap.c", "start": 2008, "end": 2031,
     "page": "Linux 6.12, mm/mmap.c, may_expand_vm()",
     "must": "if (is_data_mapping(flags) &&"},
    {"key": "src_kernel_is_data_mapping", "file": "src/mm_vma.h", "start": 388, "end": 394,
     "page": "Linux 6.12, mm/vma.h, is_data_mapping()",
     "must": "return (flags & (VM_WRITE | VM_SHARED | VM_STACK)) == VM_WRITE;"},
    {"key": "src_kernel_brk_rlimit", "file": "src/mm_mmap.c", "start": 146, "end": 154,
     "page": "Linux 6.12, mm/mmap.c, brk() against RLIMIT_DATA",
     "must": "if (check_data_rlimit(rlimit(RLIMIT_DATA), brk, mm->start_brk,"},
    {"key": "src_kernel_vm_enough_memory", "file": "src/mm_util.c", "start": 1032,
     "end": 1076,
     "page": "Linux 6.12, mm/util.c, __vm_enough_memory()",
     "must": "if (pages > totalram_pages() + total_swap_pages)"},
]


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_docs() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in DOC_QUOTES:
        path = SOURCES / record["file"]
        haystack = norm(path.read_text(encoding="utf-8"))
        found = norm(record["must"]) in haystack
        quotes.append({**record, "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in SOURCE_QUOTES:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        text = "\n".join(window)
        found = record["must"].lower() in text.lower() and bool(window)
        quotes.append({**record, "quote": text.strip("\n"), "lines": window,
                       "verified": found, "sha256": sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def main() -> None:
    docs, missing_docs = verify_docs()
    sources, missing_source = verify_sources()
    payload = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total": len(docs) + len(sources),
        "verified": sum(1 for q in docs + sources if q["verified"]),
        "docs_total": len(docs), "source_total": len(sources),
        "missing": missing_docs + missing_source,
        "quotes": docs, "source_quotes": sources,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(docs)} ({len(missing_docs)} missing), sources {len(sources)} "
          f"({len(missing_source)} missing)")
    for key in missing_docs + missing_source:
        print("  MISSING", key)


if __name__ == "__main__":
    main()
