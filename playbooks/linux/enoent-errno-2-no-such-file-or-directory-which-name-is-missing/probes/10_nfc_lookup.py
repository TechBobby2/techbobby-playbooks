#!/usr/bin/env python3
"""A name stored in NFD on disk: NFC(NFC) still fails, os.listdir() finds the entry.

Five fresh child interpreters, each in a fresh temporary folder holding two subfolders:
one file stored under an NFD name (what macOS hands out) and one stored under an NFC name.
Each child tries the direct open, the "normalise my string to NFC" open, and an
os.listdir() scan that compares unicodedata.normalize("NFC", entry) with the wanted name.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "results", "10_nfc_lookup.json")
RUNS = 5
NFC_NAME = "\ud55c\uae00.txt"
NFD_NAME = unicodedata.normalize("NFD", NFC_NAME)

CHILD = r"""
import json, os, sys, unicodedata
sys.path.insert(0, sys.argv[1])
import unicode_lookup

nfc = "\ud55c\uae00.txt"
nfd = unicodedata.normalize("NFD", nfc)
payload = "payload\n"
out = {"nfc_bytes": len(nfc.encode()), "nfd_bytes": len(nfd.encode()),
       "nfc_is_nfd_input": nfc != nfd}

# --- the file is stored under the NFD name (macOS-style disk), the caller has NFC
os.mkdir("nfd")
with open(os.path.join("nfd", nfd), "w", encoding="utf-8") as handle:
    handle.write(payload)
row = {"wanted_repr": repr(nfc), "listdir_repr": [repr(e) for e in os.listdir("nfd")]}
try:
    open(os.path.join("nfd", nfc)).close()
    row["direct"] = "opened"
except OSError as exc:
    row.update({"direct": "raised", "direct_exc": type(exc).__name__,
                "direct_errno": exc.errno, "direct_filename_repr": repr(exc.filename)})
rebuilt = unicodedata.normalize("NFC", nfc)
row["rebuilt_repr"] = repr(rebuilt)
try:
    open(os.path.join("nfd", rebuilt)).close()
    row["rebuilt"] = "opened"
except OSError as exc:
    row.update({"rebuilt": "raised", "rebuilt_exc": type(exc).__name__,
                "rebuilt_errno": exc.errno})
target = unicodedata.normalize("NFC", nfc)
matches = [e for e in os.listdir("nfd") if unicodedata.normalize("NFC", e) == target]
row["matches"] = len(matches)
if matches:
    entry = matches[0]
    row.update({"entry_repr": repr(entry), "entry_equals_wanted": entry == nfc,
                "entry_is_nfd": entry == nfd})
    with open(os.path.join("nfd", entry), encoding="utf-8") as handle:
        row["read_back"] = handle.read()
    with unicode_lookup.open_by_nfc_name("nfd", nfc) as handle:
        row["helper_read_back"] = handle.read()
row["read_ok"] = row.get("read_back") == payload and row.get("helper_read_back") == payload
out["disk_nfd"] = row

# --- the file is stored under the NFC name, the caller has NFD (the Experiment A fixture)
os.mkdir("nfc")
with open(os.path.join("nfc", nfc), "w", encoding="utf-8") as handle:
    handle.write(payload)
row = {"wanted_repr": repr(nfd)}
try:
    open(os.path.join("nfc", nfd)).close()
    row["direct"] = "opened"
except OSError as exc:
    row.update({"direct": "raised", "direct_exc": type(exc).__name__,
                "direct_errno": exc.errno})
rebuilt = unicodedata.normalize("NFC", nfd)
try:
    with open(os.path.join("nfc", rebuilt), encoding="utf-8") as handle:
        row["rebuilt_read"] = handle.read()
    row["rebuilt"] = "opened"
except OSError as exc:
    row.update({"rebuilt": "raised", "rebuilt_errno": exc.errno})
target = unicodedata.normalize("NFC", nfd)
matches = [e for e in os.listdir("nfc") if unicodedata.normalize("NFC", e) == target]
row["matches"] = len(matches)
row["entry_equals_nfc"] = bool(matches) and matches[0] == nfc
row["helper_ok"] = unicode_lookup.open_by_nfc_name("nfc", nfd).read() == payload
out["disk_nfc"] = row
print(json.dumps(out, ensure_ascii=False))
"""


def run_once() -> dict:
    folder = tempfile.mkdtemp(prefix="enoent-nfc-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, "-c", CHILD, os.path.join(ROOT, "sandbox")],
                              cwd=folder, capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"child exited {done.returncode}: {done.stderr[-300:]}")
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    out = first["disk_nfd"]
    summary = {
        "runs": RUNS,
        "identical": sum(1 for key in keys if key == keys[0]),
        "nfc_bytes": first["nfc_bytes"],
        "nfd_bytes": first["nfd_bytes"],
        "disk_nfd": {
            "direct_errno": out.get("direct_errno"),
            "direct_exc": out.get("direct_exc"),
            "rebuilt_errno": out.get("rebuilt_errno"),
            "rebuilt_exc": out.get("rebuilt_exc"),
            "matches": out.get("matches"),
            "entry_is_nfd": out.get("entry_is_nfd"),
            "entry_equals_wanted": out.get("entry_equals_wanted"),
            "read_ok": out.get("read_ok"),
        },
        "disk_nfc": {
            "direct_errno": first["disk_nfc"].get("direct_errno"),
            "rebuilt": first["disk_nfc"].get("rebuilt"),
            "matches": first["disk_nfc"].get("matches"),
            "entry_equals_nfc": first["disk_nfc"].get("entry_equals_nfc"),
            "helper_ok": first["disk_nfc"].get("helper_ok"),
        },
    }
    record = {"meta": {"python": platform.python_version(), "runs_each": RUNS,
                       "nfc_name": NFC_NAME, "nfd_name": NFD_NAME},
              "first": first, "runs": runs, "summary": summary}
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(first, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
