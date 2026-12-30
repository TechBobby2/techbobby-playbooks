#!/usr/bin/env python3
"""Verify every quoted documentation passage and source line range against the saved files."""
from __future__ import annotations

import html
import json
import pathlib
import re
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS = ROOT / "sources" / "docs"
SRC = ROOT / "sources" / "src"
OUT = ROOT / "results" / "05_sources.json"

DOC_QUOTES = [
    {"key": "view_mutation", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (dictionary view objects)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#dict-views",
     "must": "Iterating views while adding or deleting entries in the dictionary may raise "
             "a RuntimeError or fail to iterate over all entries."},
    {"key": "dict_order", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (dict)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#dict",
     "must": "Dictionaries preserve insertion order."},
    {"key": "dict_iter", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (dict)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#dict",
     "must": "Return an iterator over the keys of the dictionary."},
    {"key": "dict_copy", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (dict)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#dict.copy",
     "must": "Return a shallow copy of the dictionary."},
    {"key": "set_pop", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (set)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#frozenset.pop",
     "must": "Remove and return an arbitrary element from the set."},
    {"key": "set_copy", "file": "library_stdtypes.html",
     "page": "Python 3.12 docs, Built-in Types (set)",
     "url": "https://docs.python.org/3.12/library/stdtypes.html#frozenset.copy",
     "must": "Return a shallow copy of the set."},
    {"key": "runtimeerror", "file": "library_exceptions.html",
     "page": "Python 3.12 docs, Built-in Exceptions",
     "url": "https://docs.python.org/3.12/library/exceptions.html#RuntimeError",
     "must": "Raised when an error is detected that doesn\u2019t fall in any of the other "
             "categories."},
    {"key": "list_loop", "file": "tutorial_datastructures.html",
     "page": "Python 3.12 tutorial, Data Structures",
     "url": "https://docs.python.org/3.12/tutorial/datastructures.html#looping-techniques",
     "must": "It is sometimes tempting to change a list while you are looping over it; "
             "however, it is often simpler and safer to create a new list instead."},
    {"key": "switch_interval", "file": "library_sys.html",
     "page": "Python 3.12 docs, sys.setswitchinterval",
     "url": "https://docs.python.org/3.12/library/sys.html#sys.setswitchinterval",
     "must": "This floating-point value determines the ideal duration of the \u201ctimeslices\u201d "
             "allocated to concurrently running Python threads."},
    {"key": "gil", "file": "library_threading.html",
     "page": "Python 3.12 docs, threading",
     "url": "https://docs.python.org/3.12/library/threading.html"
            "#threading-thread-based-parallelism",
     "must": "In CPython, due to the Global Interpreter Lock, only one thread can execute "
             "Python code at once"},
    {"key": "json_indent", "file": "library_json.html",
     "page": "Python 3.12 docs, json",
     "url": "https://docs.python.org/3.12/library/json.html#json.dumps",
     "must": "If indent is a non-negative integer or string, then JSON array elements and "
             "object members will be pretty-printed with that indent level."},
    {"key": "deque_threadsafe", "file": "library_collections.html",
     "page": "Python 3.12 docs, collections.deque",
     "url": "https://docs.python.org/3.12/library/collections.html#collections.deque",
     "must": "Deques support thread-safe, memory efficient appends and pops from either "
             "side of the deque"},
]

SOURCE_QUOTES = [
    {"key": "dictiter_check", "file": "Objects__dictobject.c", "start": 4056, "end": 4061,
     "must": "dictionary changed size during iteration"},
    {"key": "dict_keys_changed", "file": "Objects__dictobject.c", "start": 4096, "end": 4101,
     "must": "dictionary keys changed during iteration"},
    {"key": "dictiter_scan", "file": "Objects__dictobject.c", "start": 4074, "end": 4082,
     "must": "if (i >= n)"},
    {"key": "dict_copy", "file": "Objects__dictobject.c", "start": 3007, "end": 3010,
     "must": "return PyDict_Copy((PyObject*)mp);"},
    {"key": "setiter_check", "file": "Objects__setobject.c", "start": 804, "end": 809,
     "must": "Set changed size during iteration"},
    {"key": "listiter_next", "file": "Objects__listobject.c", "start": 3272, "end": 3276,
     "must": "if (it->it_index < PyList_GET_SIZE(seq)) {"},
    {"key": "dequeiter_check", "file": "Modules___collectionsmodule.c", "start": 1742,
     "end": 1747, "must": "deque mutated during iteration"},
    {"key": "odictiter_check", "file": "Objects__odictobject.c", "start": 1656, "end": 1661,
     "must": "OrderedDict mutated during iteration"},
    {"key": "json_encoder_choose", "file": "Lib_json_encoder.py", "start": 247, "end": 258,
     "must": "and self.indent is None):"},
    {"key": "json_iterencode_items", "file": "Lib_json_encoder.py", "start": 354, "end": 357,
     "must": "items = dct.items()"},
    {"key": "json_c_encoder_loop", "file": "Modules__json.c", "start": 1595, "end": 1599,
     "must": "while (PyDict_Next(dct, &pos, &key, &value)) {"},
    {"key": "json_encoder_313_indent", "file": "Lib_json_encoder_313.py", "start": 249,
     "end": 253, "must": "if self.indent is None or isinstance(self.indent, str):"},
]

GITHUB = "https://github.com/python/cpython/blob"
SOURCE_URLS = {
    "Objects__dictobject.c": GITHUB + "/v3.12.16/Objects/dictobject.c",
    "Objects__setobject.c": GITHUB + "/v3.12.16/Objects/setobject.c",
    "Objects__listobject.c": GITHUB + "/v3.12.16/Objects/listobject.c",
    "Objects__odictobject.c": GITHUB + "/v3.12.16/Objects/odictobject.c",
    "Modules___collectionsmodule.c": GITHUB + "/v3.12.16/Modules/_collectionsmodule.c",
    "Lib_json_encoder.py": GITHUB + "/v3.12.16/Lib/json/encoder.py",
    "Modules__json.c": GITHUB + "/v3.12.16/Modules/_json.c",
    "Lib_collections__init__.py": GITHUB + "/v3.12.16/Lib/collections/__init__.py",
    "Lib_json_encoder_313.py": GITHUB + "/3.13/Lib/json/encoder.py",
}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,;:])", r"\1", text)
    text = text.replace(" 's", "'s")
    return text


def doc_text(path: pathlib.Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.S)
    raw = re.sub(r"<style.*?</style>", " ", raw, flags=re.S)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return norm(html.unescape(raw))


def main() -> None:
    quotes = []
    missing = []
    for item in DOC_QUOTES:
        text = doc_text(DOCS / item["file"])
        needle = norm(item["must"])
        found = needle in text
        if found:
            at = text.index(needle)
            quotes.append({"key": item["key"], "file": item["file"], "page": item["page"],
                           "url": item.get("url", ""),
                           "quote": text[at:at + len(needle)], "must": item["must"],
                           "chars": len(needle), "found": True,
                           "context": text[max(0, at - 60):at + len(needle) + 60]})
        else:
            missing.append({"key": item["key"], "file": item["file"], "must": item["must"]})
    source_quotes = []
    for item in SOURCE_QUOTES:
        lines = (SRC / item["file"]).read_text(encoding="utf-8", errors="replace").splitlines()
        window = lines[item["start"] - 1:item["end"]]
        joined = "\n".join(line.rstrip() for line in window)
        ok = item["must"] in joined
        base = SOURCE_URLS.get(item["file"], "")
        record = {"key": item["key"], "file": item["file"], "start": item["start"],
                  "end": item["end"], "lines": window, "must": item["must"], "found": ok,
                  "url": f"{base}#L{item['start']}-L{item['end']}" if base else ""}
        if ok:
            source_quotes.append(record)
        else:
            missing.append({"key": item["key"], "file": item["file"], "must": item["must"]})
    payload = {
        "docs_total": len(DOC_QUOTES), "source_total": len(SOURCE_QUOTES),
        "total": len(DOC_QUOTES) + len(SOURCE_QUOTES),
        "verified": len(quotes) + len(source_quotes),
        "missing": missing, "quotes": quotes, "source_quotes": source_quotes,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(quotes)}/{len(DOC_QUOTES)}, source {len(source_quotes)}/{len(SOURCE_QUOTES)}, "
          f"missing {len(missing)}")
    for item in missing:
        print("  MISSING", item["key"], item["file"], "|", item["must"][:90])
    for record in source_quotes:
        first = next((line.strip() for line in record["lines"] if line.strip()), "")
        print(f"  src {record['key']:22} {record['file']}:{record['start']}-{record['end']} "
              f"| {first[:70]}")


if __name__ == "__main__":
    main()
