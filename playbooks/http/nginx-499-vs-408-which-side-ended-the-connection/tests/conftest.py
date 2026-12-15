"""Put sandbox/ on the path so the shipped module imports by name, as it does from the archive."""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))
