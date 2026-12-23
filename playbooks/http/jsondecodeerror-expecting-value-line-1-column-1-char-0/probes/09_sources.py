"""Verify every quotation (documentation pages and saved sources) against its saved text.

    python3 probes/09_sources.py     # writes results/09_sources.json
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
    return text


QUOTES = [
    {"key": "pydoc_jsondecodeerror", "file": "json-docs.txt", "start": 1380, "end": 1386,
     "page": "Python 3.12 json — exceptions",
     "must": "When the data being deserialized is not a valid JSON document"},
    {"key": "pydoc_loads_raises", "file": "json-docs.txt", "start": 1779, "end": 1782,
     "page": "Python 3.12 json — json.loads()",
     "must": "If the data being deserialized is not a valid JSON document, a JSONDecodeError "
             "will be raised"},
    {"key": "pydoc_pos", "file": "json-docs.txt", "start": 2419, "end": 2421,
     "page": "Python 3.12 json — JSONDecodeError.pos",
     "must": "The start index of doc where parsing failed"},
    {"key": "pydoc_lineno", "file": "json-docs.txt", "start": 2434, "end": 2436,
     "page": "Python 3.12 json — JSONDecodeError.lineno",
     "must": "The line corresponding to pos"},
    {"key": "pydoc_colno", "file": "json-docs.txt", "start": 2449, "end": 2451,
     "page": "Python 3.12 json — JSONDecodeError.colno",
     "must": "The column corresponding to pos"},
    {"key": "pydoc_json_intro", "file": "json-docs.txt", "start": 13, "end": 31,
     "page": "Python 3.12 json — introduction",
     "must": "is a lightweight data interchange format inspired by JavaScript object literal "
             "syntax"},
    {"key": "requests_doc_json", "file": "requests-api.txt", "start": 3760, "end": 3786,
     "page": "requests API — Response.json()",
     "must": "Decodes the JSON response body (if any) as a Python object"},
    {"key": "rfc8259_utf8", "file": "rfc8259.txt", "start": 485, "end": 486,
     "page": "RFC 8259 section 8.1, Character Encoding",
     "must": "JSON text exchanged between systems that are not part of a closed ecosystem "
             "MUST be encoded using UTF-8"},
    {"key": "rfc8259_bom", "file": "rfc8259.txt", "start": 494, "end": 498,
     "page": "RFC 8259 section 8.1, Character Encoding",
     "must": "Implementations MUST NOT add a byte order mark (U+FEFF) to the beginning of a "
             "networked-transmitted JSON text"},
]

SOURCE_QUOTES = [
    {"key": "src_jsondecodeerror", "file": "clients/json_decoder.py", "start": 31, "end": 41,
     "page": "CPython 3.12.16, json/decoder.py, JSONDecodeError",
     "must": "lineno = doc.count('\\n', 0, pos) + 1"},
    {"key": "src_expecting_value", "file": "clients/json_decoder.py", "start": 188, "end": 189,
     "page": "CPython 3.12.16, json/decoder.py, _parse_object()",
     "must": 'raise JSONDecodeError("Expecting value", s, err.value) from None'},
    {"key": "src_extra_data", "file": "clients/json_decoder.py", "start": 340, "end": 341,
     "page": "CPython 3.12.16, json/decoder.py, decode()",
     "must": 'raise JSONDecodeError("Extra data", s, end)'},
    {"key": "src_bom_string", "file": "clients/json_init.py", "start": 333, "end": 336,
     "page": "CPython 3.12.16, json/__init__.py, loads()",
     "must": "Unexpected UTF-8 BOM (decode using utf-8-sig)"},
    {"key": "src_detect_encoding", "file": "clients/json_init.py", "start": 244, "end": 252,
     "page": "CPython 3.12.16, json/__init__.py, detect_encoding()",
     "must": "return 'utf-8-sig'"},
    {"key": "src_httpx_json", "file": "clients/httpx_models.py", "start": 831, "end": 832,
     "page": "httpx 0.28.1, _models.py, Response.json()",
     "must": "return jsonlib.loads(self.content, **kwargs)"},
    {"key": "src_requests_json", "file": "clients/requests_models.py", "start": 1115, "end": 1120,
     "page": "requests 2.34.2, models.py, Response.json()",
     "must": "return complexjson.loads(self.text, **kwargs)"},
    {"key": "src_requests_exception", "file": "clients/requests_exceptions.py", "start": 42,
     "end": 43, "page": "requests 2.34.2, exceptions.py",
     "must": "class JSONDecodeError(InvalidJSONError, CompatJSONDecodeError):"},
    {"key": "src_fastapi_json_invalid", "file": "clients/fastapi_routing.py", "start": 476,
     "end": 491, "page": "fastapi 0.162.7, routing.py, get_request_handler()",
     "must": '"type": "json_invalid"'},
    {"key": "src_starlette_json", "file": "clients/starlette_requests.py", "start": 264,
     "end": 269, "page": "starlette 1.10.0, requests.py, Request.json()",
     "must": "self._json = json.loads(body)"},
    {"key": "src_flask_on_failed", "file": "clients/flask_wrappers.py", "start": 212, "end": 219,
     "page": "flask 3.1.3, wrappers.py, Request.on_json_loading_failed()",
     "must": "raise BadRequest() from ebr"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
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
        print(f"  {record['key']:28} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:100]}")


if __name__ == "__main__":
    main()
