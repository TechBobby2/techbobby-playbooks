"""anchor(): put the nearest project root on sys.path when a script is run by path."""
from pathlib import Path
import sys


def anchor(marker: str = "pyproject.toml") -> Path:
    here = Path(__file__).resolve()
    for folder in (here.parent, *here.parents):
        if (folder / marker).exists():
            if str(folder) not in sys.path:
                sys.path.insert(0, str(folder))
            return folder
    raise ModuleNotFoundError(f"no {marker} above {here}")


if __name__ == "__main__":
    anchor()
