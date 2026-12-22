"""Unit tests for pathdoctor: entry kinds, .pth parsing, lookup and the five verdicts."""
from __future__ import annotations

import sys
from pathlib import Path

import pathdoctor


def make_project(tmp_path: Path) -> Path:
    proj = tmp_path / "proj"
    (proj / "app").mkdir(parents=True)
    (proj / "app" / "__init__.py").write_text('"""demo"""\n')
    (proj / "scripts").mkdir()
    (proj / "scripts" / "run.py").write_text("import app\n")
    return proj


def test_entry_kind_names_each_role(tmp_path):
    stdlib = str(tmp_path / "lib" / "python3.12")
    assert pathdoctor.entry_kind("", cwd=str(tmp_path), stdlib=stdlib) == "cwd (empty string)"
    assert pathdoctor.entry_kind("/x/python312.zip", stdlib=stdlib) == "stdlib zip"
    assert pathdoctor.entry_kind(stdlib + "/lib-dynload", stdlib=stdlib) == "lib-dynload"
    assert pathdoctor.entry_kind("/x/site-packages", stdlib=stdlib) == "site-packages"
    assert pathdoctor.entry_kind(stdlib, stdlib=stdlib) == "stdlib"
    assert pathdoctor.entry_kind(str(tmp_path), cwd=str(tmp_path), stdlib=stdlib) == "cwd"
    assert pathdoctor.entry_kind("/somewhere/else", cwd=str(tmp_path), stdlib=stdlib) == "other"


def test_read_pth_splits_paths_imports_and_comments(tmp_path):
    pth = tmp_path / "extra.pth"
    pth.write_text("# comment\n\nproj\n  spaced/line  \nimport sys; x = 1\n",
                   encoding="utf-8")
    parsed = pathdoctor.read_pth(str(pth))
    assert parsed["entries"] == ["proj", "  spaced/line  "]
    assert parsed["imports"] == ["import sys; x = 1"]


def test_module_file_and_locate_above(tmp_path):
    proj = make_project(tmp_path)
    assert pathdoctor.module_file(str(proj), "app") == str(proj / "app" / "__init__.py")
    assert pathdoctor.module_file(str(proj / "app"), "app") is None
    candidates = pathdoctor.locate_above(str(proj / "scripts" / "run.py"), "app")
    assert candidates == [str(proj)]


def test_diagnose_project_root_missing(tmp_path):
    proj = make_project(tmp_path)
    script = str(proj / "scripts" / "run.py")
    report = pathdoctor.diagnose("app", sys_path=[str(proj / "scripts"), "/usr/lib/python3.12"],
                                 script=script, cwd=str(proj))
    assert report.verdict == "project_root_missing"
    assert report.candidates == [str(proj)]
    assert "python -m app.main" in report.hint


def test_diagnose_importable_shadowed_and_namespace(tmp_path):
    proj = make_project(tmp_path)
    report = pathdoctor.diagnose("app", sys_path=[str(proj / "scripts"), str(proj)],
                                 script=str(proj / "scripts" / "run.py"))
    assert report.verdict == "importable"
    assert report.origin == str(proj / "app" / "__init__.py")

    vendor = tmp_path / "vendor"
    (vendor / "app").mkdir(parents=True)
    (vendor / "app" / "__init__.py").write_text("")
    shadowed = pathdoctor.diagnose("app", sys_path=[str(proj), str(vendor)])
    assert shadowed.verdict == "shadowed"
    assert shadowed.origin == str(proj / "app" / "__init__.py")
    assert shadowed.copies == [str(vendor / "app" / "__init__.py")]

    ns = tmp_path / "nsroot"
    (ns / "app").mkdir(parents=True)
    (ns / "app" / "marker.txt").write_text("")
    namespace = pathdoctor.diagnose("app", sys_path=[str(ns)])
    assert namespace.verdict == "namespace_only"
    assert namespace.origin.startswith("namespace:")

    missing = pathdoctor.diagnose("nosuchpkg", sys_path=[str(tmp_path)])
    assert missing.verdict == "missing"


def test_diagnose_builtin_module_is_importable():
    report = pathdoctor.diagnose("sys", sys_path=[])
    assert report.verdict == "importable"
    assert report.origin == "<builtin>"


def test_cli_exit_code_for_missing_root(tmp_path, monkeypatch):
    proj = make_project(tmp_path)
    script = str(proj / "scripts" / "run.py")
    code = pathdoctor.main(["app", "--script", script])
    assert code == 1          # the pytest process sys.path has no tmp proj
    assert str(proj) not in sys.path


def test_diagnose_from_project_root_simulates_the_script_folder(tmp_path):
    """run from the root, sys.path[0] is the root; app/main.py must still be judged from app/."""
    proj = make_project(tmp_path)
    (proj / "app" / "main.py").write_text("import app\n")
    script = str(proj / "app" / "main.py")
    report = pathdoctor.diagnose("app", sys_path=[str(proj), "/usr/lib/python3.12"],
                                 script=script, cwd=str(proj))
    assert report.launch == "script"
    assert report.entry0 == str(proj / "app") and report.entry0_kind == "script dir"
    assert report.verdict == "project_root_missing"
    assert report.candidates == [str(proj)]
    module_launch = pathdoctor.diagnose("app", sys_path=[str(proj)], script="-m", cwd=str(proj))
    assert module_launch.entry0 == "" and module_launch.verdict == "importable"


def test_symlinked_script_is_resolved_before_looking_above(tmp_path):
    """A launcher symlinked into other/bin/ is judged by the real script's folder."""
    import os
    proj = make_project(tmp_path)
    other = tmp_path / "other"
    (other / "bin").mkdir(parents=True)
    link = other / "bin" / "link.py"
    link.symlink_to(proj / "scripts" / "run.py")
    report = pathdoctor.diagnose("app", sys_path=[str(other / "bin"), "/usr/lib/python3.12"],
                                 script=str(link), cwd=str(other))
    real_proj = os.path.realpath(str(proj))
    assert report.entry0 == os.path.join(real_proj, "scripts")
    assert report.verdict == "project_root_missing"
    assert report.candidates == [real_proj]


def test_safe_path_with_pythonpath_keeps_the_root_at_entry0(tmp_path):
    """-P (sys.flags.safe_path) prepends nothing, so PYTHONPATH's project root stands."""
    import os
    import shutil
    import subprocess
    proj = make_project(tmp_path)
    shutil.copy(Path(pathdoctor.__file__), proj / "pathdoctor.py")
    env = {key: value for key, value in os.environ.items() if key != "PYTHONSAFEPATH"}
    env["PYTHONPATH"] = str(proj)
    done = subprocess.run([sys.executable, "-P", "pathdoctor.py", "app",
                           "--script", "scripts/run.py"],
                          cwd=str(proj), capture_output=True, text=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "verdict: importable" in done.stdout
    assert f"module app: found at {proj / 'app' / '__init__.py'}" in done.stdout


def test_cli_copied_into_the_root_does_not_call_app_main_importable(tmp_path):
    """The recorded failure: pathdoctor.py in the project root judged app/main.py importable."""
    import shutil
    import subprocess
    proj = make_project(tmp_path)
    (proj / "app" / "main.py").write_text("import app\n")
    shutil.copy(Path(pathdoctor.__file__), proj / "pathdoctor.py")
    done = subprocess.run([sys.executable, "pathdoctor.py", "app", "--script", "app/main.py"],
                          cwd=str(proj), capture_output=True, text=True, timeout=60)
    assert done.returncode == 1
    assert f"sys.path[0]: script dir -> '{proj / 'app'}'" in done.stdout
    assert "verdict: project_root_missing" in done.stdout
    assert "verdict: importable" not in done.stdout
    fixed = subprocess.run([sys.executable, "pathdoctor.py", "app", "--script=-m"],
                           cwd=str(proj), capture_output=True, text=True, timeout=60)
    assert fixed.returncode == 0 and "verdict: importable" in fixed.stdout
