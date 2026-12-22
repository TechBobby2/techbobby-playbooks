"""Verify every quotation (documentation and installed CPython source) against its saved text.

    python3 probes/07_sources.py     # writes results/07_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "07_sources.json"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


QUOTES = [
    {"key": "cmd_c", "file": "python-cmdline.txt", "start": 172, "end": 181,
     "page": "Python documentation, using/cmdline, -c",
     "must": "the current directory will be added to the start of sys.path"},
    {"key": "cmd_m_intro", "file": "python-cmdline.txt", "start": 214, "end": 217,
     "page": "Python documentation, using/cmdline, -m",
     "must": "Locate the module using the standard import mechanism"},
    {"key": "cmd_m_cwd", "file": "python-cmdline.txt", "start": 253, "end": 264,
     "page": "Python documentation, using/cmdline, -m",
     "must": "the current directory will be added to the start of sys.path"},
    {"key": "cmd_i", "file": "python-cmdline.txt", "start": 897, "end": 920,
     "page": "Python documentation, using/cmdline, -I",
     "must": "ignores all PYTHON* environment variables"},
    {"key": "cmd_p", "file": "python-cmdline.txt", "start": 1019, "end": 1024,
     "page": "Python documentation, using/cmdline, -P",
     "must": "prepend the potentially unsafe path"},
    {"key": "cmd_safepath_env", "file": "python-cmdline.txt", "start": 2376, "end": 2381,
     "page": "Python documentation, using/cmdline, PYTHONSAFEPATH",
     "must": "don’t prepend a potentially unsafe path"},
    {"key": "tut_symlink", "file": "python-tutorial-modules.txt", "start": 703, "end": 707,
     "page": "Python tutorial, 6.1.2, module search path",
     "must": "the directory containing the symlink is not added to the module search path"},
    {"key": "tut_script_dir", "file": "python-tutorial-modules.txt", "start": 712, "end": 721,
     "page": "Python tutorial, 6.1.2, module search path",
     "must": "directory containing the script being run is placed at the beginning of the search path"},
    {"key": "sys_path", "file": "python-sys.txt", "start": 5304, "end": 5308,
     "page": "Python documentation, sys.path",
     "must": "A list of strings that specifies the search path for modules"},
    {"key": "sys_path_prepend", "file": "python-sys.txt", "start": 5311, "end": 5337,
     "page": "Python documentation, sys.path",
     "must": "prepend the script’s directory. If it’s a symbolic link, resolve symbolic links"},
    {"key": "sys_dont_write", "file": "python-sys.txt", "start": 1154, "end": 1168,
     "page": "Python documentation, sys.dont_write_bytecode",
     "must": "Python won’t try to write .pyc files on the import of source modules"},
    {"key": "site_pth", "file": "python-site.txt", "start": 173, "end": 187,
     "page": "Python documentation, site, path configuration files",
     "must": "contains additional items (one per line) to be appended to sys.path"},
    {"key": "site_import_line", "file": "python-site.txt", "start": 190, "end": 195,
     "page": "Python documentation, site, path configuration files",
     "must": "lines starting with import (followed by space or tab) are executed with exec()"},
    {"key": "site_alphabetical", "file": "python-site.txt", "start": 497, "end": 512,
     "page": "Python documentation, site, path configuration files",
     "must": "comes alphabetically before foo.pth"},
    {"key": "pycompile_default", "file": "python-pycompile.txt", "start": 176, "end": 189,
     "page": "Python documentation, py_compile",
     "must": "the default is PycInvalidationMode.TIMESTAMP"},
    {"key": "pep552_modes", "file": "pep552.txt", "start": 281, "end": 301,
     "page": "PEP 552, hash-based .pyc files",
     "must": "unchecked-hash corresponding to the values of PycInvalidationMode"},
    {"key": "pep552_header", "file": "pep552.txt", "start": 182, "end": 188,
     "page": "PEP 552, hash-based .pyc files",
     "must": "lowest bit of the bit field",
     "ellipsis": True,
     "sentences": [
         "If the bit field is 0, the pyc is a traditional timestamp-based pyc.",
         "If the lowest bit of the bit field is set, the pyc is a hash-based pyc.",
     ]},
    {"key": "import_namespace", "file": "python-import.txt", "start": 323, "end": 338,
     "page": "Python documentation, reference/import, namespace packages",
     "must": "With namespace packages, there is no parent/__init__.py file"},
]

SOURCE_QUOTES = [
    {"key": "src_site_doc", "file": "clients/cpython-3.12.16/site.py", "start": 161, "end": 165,
     "page": "CPython 3.12.16, site.py, addpackage",
     "must": "Process a .pth file within the site-packages directory"},
    {"key": "src_site_append", "file": "clients/cpython-3.12.16/site.py", "start": 199, "end": 212,
     "page": "CPython 3.12.16, site.py, addpackage",
     "must": "sys.path.append(dir)"},
    {"key": "src_ts_validate",
     "file": "clients/cpython-3.12.16/importlib_bootstrap_external.py", "start": 722, "end": 728,
     "page": "CPython 3.12.16, importlib/_bootstrap_external.py, _validate_timestamp_pyc",
     "must": "bytecode is stale"},
    {"key": "src_ts_mtime_int",
     "file": "clients/cpython-3.12.16/importlib_bootstrap_external.py", "start": 1085, "end": 1089,
     "page": "CPython 3.12.16, importlib/_bootstrap_external.py, SourceLoader.get_code",
     "must": "source_mtime = int(st['mtime'])"},
    {"key": "src_hash_validate",
     "file": "clients/cpython-3.12.16/importlib_bootstrap_external.py", "start": 748, "end": 752,
     "page": "CPython 3.12.16, importlib/_bootstrap_external.py, _validate_hash_pyc",
     "must": "match hash of source"},
    {"key": "src_hash_flags",
     "file": "clients/cpython-3.12.16/importlib_bootstrap_external.py", "start": 1100, "end": 1114,
     "page": "CPython 3.12.16, importlib/_bootstrap_external.py, SourceLoader.get_code",
     "must": "check_source = flags & 0b10 != 0"},
    {"key": "src_pycompile_default",
     "file": "clients/cpython-3.12.16/py_compile.py", "start": 72, "end": 76,
     "page": "CPython 3.12.16, py_compile.py, _get_default_invalidation_mode",
     "must": "PycInvalidationMode.CHECKED_HASH"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        picked = [norm(sentence) for sentence in spec.get("sentences", [])]
        if picked:
            quote = (" [...] " if spec.get("ellipsis") else " ").join(picked)
            ok = all(sentence in whole for sentence in picked) and spec["must"] in quote
        else:
            ok = quote in whole and spec["must"] in quote
        if not ok:
            missing.append(spec["key"])
        record = {
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "must": spec["must"], "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        }
        if picked:
            record["sentences"] = spec["sentences"]
        if spec.get("ellipsis"):
            record["ellipsis"] = True
        records.append(record)
    return records, missing


def check_manifest() -> list[str]:
    manifest = json.loads((SOURCES / "clients" / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for entry in manifest["files"]:
        path = SOURCES / "clients" / entry["relative"]
        if not path.exists():
            problems.append(f"missing source copy {entry['relative']}")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            problems.append(f"{entry['relative']} sha256 changed")
    return problems


def main() -> None:
    downloads = json.loads((SOURCES / "downloads.json").read_text(encoding="utf-8"))
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    missing += missing_source + check_manifest()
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
        print(f"  {record['key']:24} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file']}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:80]}")


if __name__ == "__main__":
    main()
