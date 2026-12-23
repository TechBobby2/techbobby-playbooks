"""Record jsonfail.py output for the example in the article."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "11_example.json"

HTML = (b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
        b"<body><h1>502 Bad Gateway</h1></body></html>")
KOREAN = '{"city": "서울", "x": }'.encode("utf-8")
VALID = b'{"ok": true}'


def run(body: bytes, args: list[str]) -> tuple[str, int]:
    done = subprocess.run([sys.executable, str(ROOT / "sandbox" / "jsonfail.py"), *args],
                          input=body, capture_output=True, cwd=ROOT)
    return (done.stdout + done.stderr).decode("utf-8").rstrip("\n"), done.returncode


def main() -> None:
    html_out, html_code = run(HTML, ["--status", "502", "--content-type", "text/html"])
    korean_out, korean_code = run(KOREAN, ["--status", "200",
                                           "--content-type", "application/json"])
    valid_out, valid_code = run(VALID, ["--status", "200",
                                        "--content-type", "application/json"])
    payload = {
        "command": "python3 jsonfail.py --status 502 --content-type text/html < body.html",
        "combined": html_out, "exit": html_code,
        "korean_command": "python3 jsonfail.py --status 200 --content-type application/json",
        "combined_korean": korean_out, "korean_exit": korean_code,
        "fits_command": "python3 jsonfail.py --status 200 --content-type application/json",
        "combined_fits": valid_out, "fits_exit": valid_code,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(html_out, "\nexit", html_code, "\n---")
    print(korean_out, "\nexit", korean_code, "\n---")
    print(valid_out, "\nexit", valid_code)


if __name__ == "__main__":
    main()
