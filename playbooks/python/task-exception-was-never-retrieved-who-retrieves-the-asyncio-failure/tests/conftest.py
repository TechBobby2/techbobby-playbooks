import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
for entry in (ROOT / "sandbox", ROOT / "probes"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
