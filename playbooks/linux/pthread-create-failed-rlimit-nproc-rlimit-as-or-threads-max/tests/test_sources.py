"""The documentation quotations: each quote sits on the saved lines it names."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = json.loads((ROOT / "results" / "03_sources.json").read_text(encoding="utf-8"))
FILES = ROOT / "sources"


def norm(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def test_19_quotes_from_12_saved_files():
    assert SOURCES["verified"] == 19
    files = {quote["file"] for quote in SOURCES["quotes"]}
    assert files == {"pthread_create.3.txt", "fork.2.txt", "setrlimit.2.txt",
                     "proc_pid_limits.5.txt", "kernel-sysctl.txt", "vm-sysctl.txt",
                     "malloc.3.txt", "mallopt.3.txt", "glibc-2.41-arena.c.txt",
                     "glibc-2.41-malloc.c.txt", "linux-6.12-fork.c.txt",
                     "linux-6.12-ucount.c.txt"}


def test_each_quote_is_on_its_named_lines():
    for quote in SOURCES["quotes"]:
        lines = (FILES / quote["file"]).read_text(encoding="utf-8").splitlines()
        slice_text = norm("\n".join(lines[quote["line_start"] - 1:quote["line_end"]]))
        assert slice_text == quote["quote"]
        assert quote["quote"] in norm("\n".join(lines))


def test_downloads_record_sha256():
    downloads = SOURCES["downloads"]
    import hashlib
    for entry in downloads["files"]:
        data = (FILES / entry["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
