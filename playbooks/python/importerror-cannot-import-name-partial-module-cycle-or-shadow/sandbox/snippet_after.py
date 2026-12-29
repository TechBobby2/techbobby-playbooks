"""Run a two-module import cycle and print what the interpreter says."""
from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
A_SOURCE = "def A():\n    return 'A'\n\ndef get_b():\n    from b import B\n    return B()\n"
B_SOURCE = "from a import A\n\ndef B():\n    return 'B'\n"


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "a.py").write_text(A_SOURCE)
        (root / "b.py").write_text(B_SOURCE)
        done = subprocess.run([sys.executable, "-c", "import a; print(a.A(), a.get_b())"],
                              cwd=root, capture_output=True, text=True, timeout=30)
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        if done.stdout.strip():
            print(done.stdout.strip())
        if lines:
            print(lines[-1].split(" (most likely")[0])
        return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
