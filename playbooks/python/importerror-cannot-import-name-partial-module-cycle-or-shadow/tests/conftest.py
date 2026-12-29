"""Put sandbox/ and probes/ on sys.path for every test and load the sources probe."""
from __future__ import annotations

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
for folder in (ROOT / "sandbox", ROOT / "probes"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
RESULTS = ROOT / "results"
SOURCES = ROOT / "sources"

_spec = importlib.util.spec_from_file_location("probe05", ROOT / "probes" / "05_sources.py")
probe05 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe05)
sys.modules["probe05"] = probe05
