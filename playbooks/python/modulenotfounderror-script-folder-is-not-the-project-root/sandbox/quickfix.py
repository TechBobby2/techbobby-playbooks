from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
