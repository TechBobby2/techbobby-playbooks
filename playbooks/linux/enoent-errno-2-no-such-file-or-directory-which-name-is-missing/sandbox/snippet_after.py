from pathlib import Path

print((Path(__file__).resolve().parent / "data.txt").read_text(encoding="utf-8"), end="")
