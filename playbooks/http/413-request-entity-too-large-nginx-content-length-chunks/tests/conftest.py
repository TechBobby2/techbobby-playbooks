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

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("probe06", ROOT / "probes" / "06_sources.py")
probe06 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe06)
sys.modules["probe06"] = probe06
