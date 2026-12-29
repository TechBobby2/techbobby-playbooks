#!/usr/bin/env python3
"""Verify every documentation passage and source line range quoted on the page."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS_DIR = ROOT / "sources" / "docs"
SRC_DIR = ROOT / "sources" / "src"
OUT = ROOT / "results" / "05_sources.json"


def tidy_doc(text: str) -> str:
    """Undo the space that tag-stripping leaves before closing punctuation."""
    text = re.sub(r"\s+([,;:!?)\]])", lambda match: match.group(1), text)
    return re.sub(r"\s+\.(?!\.)", ".", text)


def clean_text(name: str) -> str:
    text = (DOCS_DIR / name).read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return tidy_doc(text)


DOCS = [
    ("import_two_ops", "Python 3.12 Language Reference, The import system",
     "reference_import.html",
     "The import statement combines two operations; it searches for the named module, "
     "then it binds the results of that search to a name in the local scope."),
    ("sysmodules_before", "Python 3.12 Language Reference, Loading",
     "reference_import.html",
     "The module will exist in sys.modules before the loader executes the module code. "
     "This is crucial because the module code may (directly or indirectly) import itself; "
     "adding it to sys.modules beforehand prevents unbounded recursion in the worst case "
     "and multiple loading in the best."),
    ("failing_removed", "Python 3.12 Language Reference, Loading",
     "reference_import.html",
     "If loading fails, the failing module – and only the failing module – gets removed "
     "from sys.modules . Any module already in the sys.modules cache, and any module that "
     "was successfully loaded as a side-effect, must remain in the cache."),
    ("submodule_binding", "Python 3.12 Language Reference, Submodules",
     "reference_import.html",
     "When a submodule is loaded using any mechanism (e.g. importlib APIs, the import or "
     "import-from statements, or built-in __import__() ) a binding is placed in the parent "
     "module’s namespace to the submodule object."),
    ("package_init", "Python 3.12 Language Reference, Regular packages",
     "reference_import.html",
     "When a regular package is imported, this __init__.py file is implicitly executed, "
     "and the objects it defines are bound to names in the package’s namespace."),
    ("from_form", "Python 3.12 Language Reference, The import statement",
     "reference_simple_stmts.html",
     "The from form uses a slightly more complex process: find the module specified in the "
     "from clause, loading and initializing it if necessary; for each of the identifiers "
     "specified in the import clauses: check if the imported module has an attribute by "
     "that name if not, attempt to import a submodule with that name and then check the "
     "imported module again for that attribute if the attribute is not found, ImportError "
     "is raised."),
    ("import_steps", "Python 3.12 Language Reference, The import statement",
     "reference_simple_stmts.html",
     "The basic import statement (no from clause) is executed in two steps: find a "
     "module, loading and initializing it if necessary define a name or names in the "
     "local namespace for the scope where the import statement occurs."),
    ("exceptions_import", "Python 3.12 Library Reference, ImportError",
     "library_exceptions.html",
     "Raised when the import statement has troubles trying to load a module. Also raised "
     "when the “from list” in from ... import has a name that cannot be found."),
    ("exceptions_module", "Python 3.12 Library Reference, ModuleNotFoundError",
     "library_exceptions.html",
     "A subclass of ImportError which is raised by import when a module could not be "
     "located. It is also raised when None is found in sys.modules ."),
    ("typing_tc", "Python 3.12 Library Reference, typing.TYPE_CHECKING",
     "library_typing.html",
     "A special constant that is assumed to be True by 3rd party static type checkers. "
     "It is False at runtime."),
    ("pep562_getattr", "PEP 562, Specification",
     "pep0562.html",
     "If an attribute is not found on a module object through the normal lookup (i.e. "
     "object.__getattribute__ ), then __getattr__ is searched in the module __dict__ "
     "before raising an AttributeError ."),
    ("importlib_wrapper", "Python 3.12 Library Reference, importlib.import_module",
     "library_importlib.html",
     "The import_module() function acts as a simplifying wrapper around "
     "importlib.__import__() . This means all semantics of the function are derived from "
     "importlib.__import__() . The most important difference between these two functions "
     "is that import_module() returns the specified package or module (e.g. pkg.mod ), "
     "while __import__() returns the top-level package or module (e.g. pkg )."),
    ("tutorial_init", "Python 3.12 Tutorial, Packages",
     "tutorial_modules.html",
     "The __init__.py files are required to make Python treat directories containing the "
     "file as packages (unless using a namespace package , a relatively advanced "
     "feature)."),
    ("tutorial_relative", "Python 3.12 Tutorial, Intra-package References",
     "tutorial_modules.html",
     "Note that relative imports are based on the name of the current module. Since the "
     "name of the main module is always \"__main__\" , modules intended for use as the "
     "main module of a Python application must always use absolute imports."),
    ("sys_modules", "Python 3.12 Library Reference, sys.modules",
     "library_sys.html",
     "This is a dictionary that maps module names to modules which have already been "
     "loaded."),
]

SOURCE_QUOTES = [
    ("ceval_lookup", "CPython 3.12.16 Python/ceval.c", "Python_ceval.c", 2534, 2540,
     "if (_PyObject_LookupAttr(v, name, &x) != 0) {"),
    ("ceval_unknown", "CPython 3.12.16 Python/ceval.c", "Python_ceval.c", 2573, 2578,
     "cannot import name %R from %R (unknown location)"),
    ("ceval_fmt", "CPython 3.12.16 Python/ceval.c", "Python_ceval.c", 2583, 2589,
     "cannot import name %R from partially initialized module %R "),
    ("module_partial", "CPython 3.12.16 Objects/moduleobject.c", "Objects_moduleobject.c",
     825, 833, "partially initialized "),
    ("module_submodule", "CPython 3.12.16 Objects/moduleobject.c", "Objects_moduleobject.c",
     834, 839, "cannot access submodule '%U' of module '%U' "),
    ("module_plain", "CPython 3.12.16 Objects/moduleobject.c", "Objects_moduleobject.c",
     840, 844, "module '%U' has no attribute '%U'"),
    ("module_getattr", "CPython 3.12.16 Objects/moduleobject.c", "Objects_moduleobject.c",
     804, 811, "getattr = PyDict_GetItemWithError(m->md_dict, &_Py_ID(__getattr__))"),
    ("module_isspec", "CPython 3.12.16 Objects/moduleobject.c", "Objects_moduleobject.c",
     738, 756, "int initializing = PyObject_IsTrue(value);"),
    ("bootstrap_init", "CPython 3.12.16 Lib/importlib/_bootstrap.py",
     "Lib_importlib__bootstrap.py", 923, 939, "spec._initializing = True"),
    ("bootstrap_parent", "CPython 3.12.16 Lib/importlib/_bootstrap.py",
     "Lib_importlib__bootstrap.py", 1304, 1323, "# Crazy side-effects!"),
    ("bootstrap_none", "CPython 3.12.16 Lib/importlib/_bootstrap.py",
     "Lib_importlib__bootstrap.py", 1368, 1371, "halted; None in sys.modules"),
    ("bootstrap_fromlist", "CPython 3.12.16 Lib/importlib/_bootstrap.py",
     "Lib_importlib__bootstrap.py", 1408, 1427, "elif x == '*':"),
    ("import_ensure", "CPython 3.12.16 Python/import.c", "Python_import.c", 267, 291,
     "int busy = _PyModuleSpec_IsInitializing(spec);"),
    ("typing_false", "CPython 3.12.16 Lib/typing.py", "Lib_typing.py", 3159, 3160,
     "TYPE_CHECKING = False"),
]


def main() -> None:
    quotes = []
    missing = []
    for key, page, name, must in DOCS:
        text = clean_text(name)
        shown = tidy_doc(re.sub(r"\s+", " ", must))
        found = shown in text
        quotes.append({"key": key, "page": page, "file": name, "must": must,
                       "quote": shown, "found": found})
        if not found:
            missing.append({"key": key, "kind": "doc"})
    source_quotes = []
    for key, page, name, start, end, must in SOURCE_QUOTES:
        lines = (SRC_DIR / name).read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1:end]
        joined = "\n".join(chunk)
        found = must in joined
        source_quotes.append({"key": key, "page": page, "file": name, "start": start,
                              "end": end, "must": must, "lines": chunk, "found": found})
        if not found:
            missing.append({"key": key, "kind": "source"})
    record = {"total": len(DOCS) + len(SOURCE_QUOTES),
              "verified": len(DOCS) + len(SOURCE_QUOTES) - len(missing),
              "docs_total": len(DOCS), "source_total": len(SOURCE_QUOTES),
              "missing": missing, "quotes": quotes, "source_quotes": source_quotes}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(DOCS)}, source {len(SOURCE_QUOTES)}, missing {missing}")
    for row in quotes + source_quotes:
        if not row["found"]:
            print("MISSING:", row["key"])


if __name__ == "__main__":
    main()
