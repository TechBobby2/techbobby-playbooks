"""A live re-run of four launch shapes against a fresh fixture project."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUICKFIX = (ROOT / "sandbox" / "quickfix.py").read_text(encoding="utf-8")


def make(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    (proj / "app").mkdir(parents=True)
    (proj / "app" / "__init__.py").write_text('VALUE = "v1"\n')
    (proj / "app" / "__main__.py").write_text('from app import VALUE\nprint("VALUE " + VALUE)\n')
    (proj / "scripts").mkdir()
    (proj / "scripts" / "run.py").write_text('import app\nprint("OK " + app.VALUE)\n')
    (proj / "scripts" / "run_fixed.py").write_text(
        QUICKFIX + '\nimport app\nprint("OK " + app.VALUE)\n')
    return proj


def run(argv, cwd):
    return subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, timeout=60)


def test_script_dir_is_not_the_project_root_live(tmp_path):
    proj = make(tmp_path)
    done = run([sys.executable, str(proj / "scripts" / "run.py")], proj)
    assert done.returncode == 1
    assert "ModuleNotFoundError: No module named 'app'" in done.stderr


def test_module_launch_from_root_live(tmp_path):
    proj = make(tmp_path)
    done = run([sys.executable, "-m", "app"], proj)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "VALUE v1"


def test_safe_path_drops_the_cwd_live(tmp_path):
    proj = make(tmp_path)
    done = run([sys.executable, "-P", "-m", "app"], proj)
    assert done.returncode != 0
    assert "No module named" in done.stderr


def test_quickfix_script_imports_live(tmp_path):
    proj = make(tmp_path)
    done = run([sys.executable, str(proj / "scripts" / "run_fixed.py")], tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "OK v1"
