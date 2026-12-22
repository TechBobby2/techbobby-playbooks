"""Record the output pathdoctor prints on the same failing script and on a fixed launch.

    python3 probes/09_example.py     # -> results/09_example.json
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_example.json"
WORK = C.SCRATCH / "example"
DOC = ROOT / "sandbox" / "pathdoctor.py"
PY = sys.executable


def build() -> pathlib.Path:
    if WORK.exists():
        shutil.rmtree(WORK)
    proj = WORK / "proj"
    (proj / "app").mkdir(parents=True)
    (proj / "scripts").mkdir(parents=True)
    (proj / "app" / "__init__.py").write_text('"""Demo package."""\n')
    (proj / "app" / "config.py").write_text('NAME = "demo"\n')
    (proj / "app" / "main.py").write_text(C.MAIN_SRC)
    (proj / "scripts" / "run.py").write_text(C.RUN_SRC)
    return proj


def run(proj: pathlib.Path, env: dict) -> dict:
    command = [PY, str(DOC), "app", "--script", "scripts/run.py"]
    done = subprocess.run(command, cwd=str(proj), capture_output=True, text=True,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                               "LANG": "C.UTF-8", **env}, timeout=60)
    out = done.stdout.replace(str(WORK), "<fixture>").replace(str(ROOT / "sandbox"), "<sandbox>")
    return {"command": f"PYTHONPATH={env.get('PYTHONPATH', '')} python pathdoctor.py app "
                       "--script scripts/run.py",
            "rc": done.returncode, "stdout": out.strip("\n")}


def main() -> None:
    proj = build()
    plain = run(proj, {"PYTHONPATH": str(ROOT / "sandbox")})
    fixed = run(proj, {"PYTHONPATH": f"{ROOT / 'sandbox'}:{proj}"})
    sandbox = str(ROOT / "sandbox")
    plain_cmd = plain["command"].replace(sandbox, "<sandbox>")
    fixed_cmd = fixed["command"].replace(sandbox, "<sandbox>").replace(str(proj), "<fixture>/proj")
    combined = (f"$ {plain_cmd}\n{plain['stdout']}\n\n"
                f"$ {fixed_cmd}\n{fixed['stdout']}")
    payload = {"plain": plain, "fixed": fixed, "combined": combined}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(combined)


if __name__ == "__main__":
    main()
