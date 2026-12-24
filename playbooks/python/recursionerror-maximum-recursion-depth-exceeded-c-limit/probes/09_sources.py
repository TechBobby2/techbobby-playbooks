"""Verify every quotation (saved documentation pages and saved source lines) against its text.

    python3 probes/09_sources.py    # reads sources/ -> results/09_sources.json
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
OUT = ROOT / "results" / "09_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


QUOTES = [
    {"key": "doc_getrecursionlimit", "file": "pysys.txt", "start": 2934, "end": 2939,
     "page": "Python 3.12 sys — sys.getrecursionlimit()",
     "must": "This limit prevents infinite recursion from causing an overflow of the C stack and crashing Python"},
    {"key": "doc_setrecursionlimit", "file": "pysys.txt", "start": 5196, "end": 5199,
     "page": "Python 3.12 sys — sys.setrecursionlimit()",
     "must": "a too-high limit can lead to a crash"},
    {"key": "doc_setrecursionlimit_low", "file": "pysys.txt", "start": 5202, "end": 5205,
     "page": "Python 3.12 sys — sys.setrecursionlimit()",
     "must": "If the new limit is too low at the current recursion depth, a RecursionError exception is raised"},
    {"key": "doc_recursionerror", "file": "pyexceptions.txt", "start": 1176, "end": 1182,
     "page": "Python 3.12 built-in exceptions — RecursionError",
     "must": "It is raised when the interpreter detects that the maximum recursion depth"},
    {"key": "doc_stack_size", "file": "pythreading.txt", "start": 599, "end": 604,
     "page": "Python 3.12 threading — threading.stack_size()",
     "must": "a positive integer value of at least 32,768 (32 KiB)"},
    {"key": "doc_stack_minimum", "file": "pythreading.txt", "start": 613, "end": 616,
     "page": "Python 3.12 threading — threading.stack_size()",
     "must": "32 KiB is currently the minimum supported stack size value to guarantee sufficient stack space for the interpreter itself"},
    {"key": "doc_rlimit_stack", "file": "pyresource.txt", "start": 390, "end": 391,
     "page": "Python 3.12 resource — RLIMIT_STACK",
     "must": "This only affects the stack of the main thread in a multi-threaded process"},
    {"key": "doc_whatsnew312_limit", "file": "whatsnew312.txt", "start": 3032, "end": 3034,
     "page": "Python 3.12 What's New — sys.setrecursionlimit()",
     "must": "The recursion limit now applies only to Python code"},
    {"key": "doc_whatsnew311_frames", "file": "whatsnew311.txt", "start": 4028, "end": 4039,
     "page": "Python 3.11 What's New — Faster CPython",
     "must": "Most Python function calls now consume no C stack space"},
    {"key": "doc_faulthandler_c", "file": "pyfaulthandler.txt", "start": 88, "end": 89,
     "page": "Python 3.12 faulthandler — fault handler",
     "must": "The module is implemented in C, so tracebacks can be dumped on a crash"},
    {"key": "doc_faulthandler_segv", "file": "pyfaulthandler.txt", "start": 570, "end": 574,
     "page": "Python 3.12 faulthandler — Example",
     "must": "Fatal Python error: Segmentation fault"},
    {"key": "doc_json_check_circular", "file": "pyjson.txt", "start": 2029, "end": 2036,
     "page": "Python 3.12 json — json.dumps()",
     "must": "to prevent an infinite recursion (which would cause a RecursionError)"},
    {"key": "doc_json_circular_false", "file": "pyjson.txt", "start": 906, "end": 916,
     "page": "Python 3.12 json — json.dumps()",
     "must": "a circular reference will result in a RecursionError (or worse)"},
    {"key": "doc_whatsnew314_capi", "file": "whatsnew314.txt", "start": 10663, "end": 10669,
     "page": "Python 3.14 What's New — Removed C APIs",
     "must": "Remove the undocumented APIs"},
]

SOURCE_QUOTES = [
    {"key": "src_pystate_fields", "file": "src/Include_cpython_pystate.h", "start": 147, "end": 151,
     "page": "CPython 3.12.16, Include/cpython/pystate.h, PyThreadState recursion fields",
     "must": "int c_recursion_remaining;"},
    {"key": "src_limit_debug", "file": "src/Include_cpython_pystate.h", "start": 254, "end": 259,
     "page": "CPython 3.12.16, Include/cpython/pystate.h, C_RECURSION_LIMIT (Py_DEBUG)",
     "must": "#    define C_RECURSION_LIMIT 500"},
    {"key": "src_limit_x86", "file": "src/Include_cpython_pystate.h", "start": 265, "end": 272,
     "page": "CPython 3.12.16, Include/cpython/pystate.h, C_RECURSION_LIMIT (release)",
     "must": "#    define C_RECURSION_LIMIT 10000"},
    {"key": "src_tstate_init", "file": "src/Python_pystate.c", "start": 1351, "end": 1353,
     "page": "CPython 3.12.16, Python/pystate.c, init_threadstate()",
     "must": "tstate->c_recursion_remaining = C_RECURSION_LIMIT;"},
    {"key": "src_make_rec_check", "file": "src/Include_internal_pycore_ceval.h", "start": 121,
     "end": 123,
     "page": "CPython 3.12.16, Include/internal/pycore_ceval.h, _Py_MakeRecCheck()",
     "must": "return tstate->c_recursion_remaining-- <= 0;"},
    {"key": "src_enter_recursive", "file": "src/Include_internal_pycore_ceval.h", "start": 133,
     "end": 141,
     "page": "CPython 3.12.16, Include/internal/pycore_ceval.h, _Py_EnterRecursiveCallTstate()",
     "must": "return (_Py_MakeRecCheck(tstate) && _Py_CheckRecursiveCall(tstate, where));"},
    {"key": "src_check_c", "file": "src/Python_ceval.c", "start": 273, "end": 282,
     "page": "CPython 3.12.16, Python/ceval.c, _Py_CheckRecursiveCall()",
     "must": "\"maximum recursion depth exceeded%s\","},
    {"key": "src_check_py", "file": "src/Python_ceval.c", "start": 616, "end": 621,
     "page": "CPython 3.12.16, Python/ceval.c, _Py_CheckRecursiveCallPy()",
     "must": "\"maximum recursion depth exceeded\");"},
    {"key": "src_enter_py", "file": "src/Python_ceval.c", "start": 627, "end": 630,
     "page": "CPython 3.12.16, Python/ceval.c, _Py_EnterRecursivePy()",
     "must": "return (tstate->py_recursion_remaining-- <= 0) &&"},
    {"key": "src_set_limit_all", "file": "src/Python_ceval.c", "start": 244, "end": 252,
     "page": "CPython 3.12.16, Python/ceval.c, Py_SetRecursionLimit()",
     "must": "p->py_recursion_remaining = new_limit - depth;"},
    {"key": "src_set_limit_low", "file": "src/Python_sysmodule.c", "start": 1338, "end": 1344,
     "page": "CPython 3.12.16, Python/sysmodule.c, sys_setrecursionlimit_impl()",
     "must": "the limit is too low"},
    {"key": "src_doc_setlimit", "file": "src/Python_sysmodule.c", "start": 1317, "end": 1318,
     "page": "CPython 3.12.16, Python/sysmodule.c, Argument Clinic input for sys.setrecursionlimit",
     "must": "Set the maximum depth of the Python interpreter stack to n."},
    {"key": "src_getlimit_doc", "file": "src/Python_sysmodule.c", "start": 1565, "end": 1569,
     "page": "CPython 3.12.16, Python/sysmodule.c, Argument Clinic input for sys.getrecursionlimit",
     "must": "This limit prevents infinite recursion from causing an overflow of the C stack and crashing Python"},
    {"key": "src_repr_guard", "file": "src/Objects_object.c", "start": 566, "end": 571,
     "page": "CPython 3.12.16, Objects/object.c, PyObject_Repr()",
     "must": "\" while getting the repr of an object\""},
    {"key": "src_json_guard", "file": "src/Modules__json.c", "start": 1041, "end": 1055,
     "page": "CPython 3.12.16, Modules/_json.c, _parse_object_unicode() family",
     "must": "\" while decoding a JSON array \""},
    {"key": "src_pickle_guard", "file": "src/Modules__pickle.c", "start": 4389, "end": 4393,
     "page": "CPython 3.12.16, Modules/_pickle.c, save()",
     "must": "\" while pickling an object\""},
    {"key": "src_faulthandler", "file": "src/Modules_faulthandler.c", "start": 312, "end": 316,
     "page": "CPython 3.12.16, Modules/faulthandler.c, faulthandler_fatal_error()",
     "must": "PUTS(fd, \"Fatal Python error: \");"},
    {"key": "src_faulthandler_altstack", "file": "src/Modules_faulthandler.c", "start": 410,
     "end": 435,
     "page": "CPython 3.12.16, Modules/faulthandler.c, faulthandler_allocate_stack()",
     "must": "sigaltstack(&stack, &old_stack);"},
    {"key": "src_tb_cutoff", "file": "src/Python_traceback.c", "start": 974, "end": 984,
     "page": "CPython 3.12.16, Python/traceback.c, tb_print_line_repeated()",
     "must": "TB_RECURSIVE_CUTOFF = 3"},
    {"key": "src_tb_limit", "file": "src/Python_traceback.c", "start": 1057, "end": 1064,
     "page": "CPython 3.12.16, Python/traceback.c, _PyTraceBack_Print_Indented()",
     "must": "#define PyTraceBack_LIMIT 1000"},
    {"key": "src313_limit", "file": "src/Include_cpython_pystate_313.h", "start": 224,
     "end": 227,
     "page": "CPython 3.13.7, Include/cpython/pystate.h, Py_C_RECURSION_LIMIT (release)",
     "must": "define Py_C_RECURSION_LIMIT 10000"},
    {"key": "src314_ceval_stack", "file": "src/Python_ceval_314.c", "start": 486, "end": 505,
     "page": "CPython 3.14.0, Python/ceval.c, _Py_CheckRecursiveCall()",
     "must": "Stack overflow (used %d kB)%s"},
    {"key": "src314_stack_doc", "file": "src/InternalDocs_stack_protection.md", "start": 3,
     "end": 5,
     "page": "CPython 3.14, InternalDocs/stack_protection.md",
     "must": "later improved in 3.14 to use the actual stack depth"},
    {"key": "src314_stack_message", "file": "src/InternalDocs_stack_protection.md", "start": 58,
     "end": 58,
     "page": "CPython 3.14, InternalDocs/stack_protection.md",
     "must": "Stack overflow (used ... kB)"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and norm(spec["must"]) in quote
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "must": spec["must"], "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def main() -> None:
    downloads_path = SOURCES / "downloads.json"
    downloads = json.loads(downloads_path.read_text(encoding="utf-8")) if downloads_path.exists() else {}
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    missing += missing_source
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes, "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)});"
          f" missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:26} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:80]}")


if __name__ == "__main__":
    main()
