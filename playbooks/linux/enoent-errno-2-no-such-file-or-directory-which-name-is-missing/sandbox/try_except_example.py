from pathlib import Path

import enoent


def read_config(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        verdict = enoent.classify(exc, call="open")
        print(verdict["kind"], exc.filename, verdict["suggestion"])
        raise
    except PermissionError as exc:
        print("errno", exc.errno, exc.filename)
        raise
