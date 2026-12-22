"""The quick fix and anchor(): a script run by path imports its package; a module launch is
left alone."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import anchor

ROOT = Path(__file__).resolve().parent.parent
QUICKFIX = (ROOT / "sandbox" / "quickfix.py").read_text(encoding="utf-8")


def make_tree(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    (proj / "app").mkdir(parents=True)
    (proj / "app" / "__init__.py").write_text('VALUE = "ok"\n')
    (proj / "app" / "config.py").write_text('NAME = "demo"\n')
    (proj / "scripts").mkdir()
    body = QUICKFIX + "\nimport sys\nimport app.config\nprint('OK', app.config.NAME, sys.path[0])\n"
    (proj / "scripts" / "run_fixed.py").write_text(body)
    (proj / "pyproject.toml").write_text("[project]\nname = 'demo'\n")
    (proj / "scripts" / "run_anchor.py").write_text(
        "from anchor import anchor\nanchor()\nimport app.config\nprint('ANCHOR', app.config.NAME)\n")
    return proj


def run(argv, cwd):
    return subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True, timeout=60)


def test_quickfix_imports_from_any_cwd(tmp_path):
    proj = make_tree(tmp_path)
    done = run([sys.executable, str(proj / "scripts" / "run_fixed.py")], tmp_path)
    assert done.returncode == 0
    assert done.stdout.startswith("OK demo ")
    assert str(proj) in done.stdout


def test_without_quickfix_the_same_script_fails(tmp_path):
    proj = make_tree(tmp_path)
    (proj / "scripts" / "run_plain.py").write_text("import app.config\n")
    done = run([sys.executable, str(proj / "scripts" / "run_plain.py")], proj)
    assert done.returncode == 1
    assert "ModuleNotFoundError: No module named 'app'" in done.stderr


def test_anchor_finds_marker_above_and_inserts_root(tmp_path):
    proj = make_tree(tmp_path)
    (proj / "scripts" / "anchor.py").write_text(
        (ROOT / "sandbox" / "anchor.py").read_text(encoding="utf-8"))
    script = proj / "scripts" / "probe.py"
    script.write_text("import sys\nfrom anchor import anchor\nroot = anchor()\n"
                      "print(root)\nprint(str(root) in sys.path)\n")
    done = run([sys.executable, str(script)], tmp_path)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == str(proj)
    assert lines[1] == "True"


def test_anchor_raises_without_marker(tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    try:
        anchor.anchor(marker="definitely-no-such-marker.toml")
    except ModuleNotFoundError as exc:
        assert "definitely-no-such-marker.toml" in str(exc)
    else:
        raise AssertionError("anchor() should have raised")
