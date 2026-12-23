"""Put sandbox/ and probes/ on sys.path for every test and name the results folder."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
for folder in (ROOT / "sandbox", ROOT / "probes"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
RESULTS = ROOT / "results"
SOURCES = ROOT / "sources"
DRAFT = ROOT / "draft.html"
