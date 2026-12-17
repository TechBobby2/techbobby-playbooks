import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (ROOT, ROOT / "sandbox", ROOT / "probes"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
