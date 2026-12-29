"""A live re-run of a few recorded layouts on the host that runs the tests.

The recorded numbers come from one host (CPython 3.12.16). Here the assertions are the
rules the article states: a from-import cycle names the module loaded first, a plain import
cycle runs, a shadowed random.py has no hint and a shadowed email.py ends `is not a
package`, deferring the import fixes all three entry orders while moving it below the
definition passes only under `import a`, and TYPE_CHECKING / module __getattr__ each fix
their own layout.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

from cases import CASES

SANDBOX = pathlib.Path(__file__).resolve().parent.parent / "sandbox"


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    return env


def run_case(tmp_path, files: dict, argv: list[str]) -> subprocess.CompletedProcess:
    for rel, content in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return subprocess.run([sys.executable, *argv], cwd=tmp_path, capture_output=True,
                          text=True, timeout=60, env=_env())


def stderr_last(done: subprocess.CompletedProcess) -> str:
    lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    return lines[-1] if lines else ""


def test_live_from_cycle_names_the_module_loaded_first(tmp_path):
    for name, attr, module in (("from_cycle_a", "A", "a"), ("from_cycle_b", "B", "b")):
        folder = tmp_path / name
        folder.mkdir()
        spec = CASES[name]
        done = run_case(folder, spec["files"], spec["argv"])
        assert done.returncode == 1
        last = stderr_last(done)
        assert f"cannot import name '{attr}' from partially initialized module '{module}'" in last
        assert "most likely due to a circular import" in last


def test_live_plain_import_cycle_and_attribute_cycle(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    spec = CASES["plain_import_cycle"]
    done = run_case(plain, spec["files"], spec["argv"])
    assert done.returncode == 0 and done.stdout.strip() == "A B"
    attr = tmp_path / "attr"
    attr.mkdir()
    spec = CASES["attr_cycle"]
    done = run_case(attr, spec["files"], spec["argv"])
    assert done.returncode == 1
    last = stderr_last(done)
    assert "AttributeError: partially initialized module 'a' has no attribute 'A'" in last
    assert "most likely due to a circular import" in last


def test_live_shadow_random_has_no_hint(tmp_path):
    spec = CASES["shadow_random"]
    done = run_case(tmp_path, spec["files"], spec["argv"])
    assert done.returncode == 1
    last = stderr_last(done)
    assert "ImportError: cannot import name 'SystemRandom' from 'random'" in last
    assert "partially initialized" not in last and "circular import" not in last
    assert str(tmp_path / "random.py") in last


def test_live_shadow_email_carries_email_dot_parser(tmp_path):
    (tmp_path / "email.py").write_text("import http.client\n", encoding="utf-8")
    probe = (
        "import sys\n"
        "try:\n"
        "    from email.parser import Parser\n"
        "except ImportError as err:\n"
        "    top = err.name.partition('.')[0]\n"
        "    print(type(err).__name__)\n"
        "    print(err.name)\n"
        "    print(err.path)\n"
        "    print(top, top in sys.stdlib_module_names)\n"
        "    print(str(err).endswith('is not a package'))\n"
    )
    (tmp_path / "probe.py").write_text(probe, encoding="utf-8")
    done = subprocess.run([sys.executable, "probe.py"], cwd=tmp_path, capture_output=True,
                          text=True, timeout=60, env=_env())
    lines = done.stdout.strip().splitlines()
    assert lines == ["ModuleNotFoundError", "email.parser", "None", "email True", "True"]
    assert done.returncode == 0


def test_live_deferred_fix_and_entry_orders(tmp_path):
    deferred = tmp_path / "deferred"
    deferred.mkdir()
    spec = CASES["deferred_fix"]
    done = run_case(deferred, spec["files"], spec["argv"])
    assert done.returncode == 0 and done.stdout.strip() == "A->B"
    bottom = tmp_path / "bottom"
    bottom.mkdir()
    spec = CASES["bottom_fix"]
    done = run_case(bottom, spec["files"], spec["argv"])
    assert done.returncode == 0 and done.stdout.strip() == "A B"
    # The same bottom_fix file fails when the edited file runs first.
    failed = subprocess.run([sys.executable, "a.py"], cwd=bottom, capture_output=True,
                            text=True, timeout=60, env=_env())
    assert failed.returncode == 1
    assert "cannot import name 'B' from partially initialized module 'b'" in stderr_last(failed)


def test_live_typing_fix_and_getattr_fix(tmp_path):
    typing = tmp_path / "typing"
    typing.mkdir()
    spec = CASES["typing_fix"]
    done = run_case(typing, spec["files"], spec["argv"])
    assert done.returncode == 0 and done.stdout.strip() == "A"
    getattr_fix = tmp_path / "getattr"
    getattr_fix.mkdir()
    spec = CASES["getattr_fix"]
    done = run_case(getattr_fix, spec["files"], spec["argv"])
    assert done.returncode == 0 and done.stdout.strip() == "2 1"


def test_live_graph_cli_sees_the_cycle(tmp_path):
    proc = subprocess.run([sys.executable, "importcycle.py", "--graph", "demo/cycle"],
                          cwd=SANDBOX, capture_output=True, text=True, timeout=60,
                          env=_env())
    assert proc.returncode == 0 and proc.stdout.strip() == "cycle: a -> b -> a"
    parsed = subprocess.run([sys.executable, "importcycle.py", "--text",
                             "ModuleNotFoundError: No module named 'email.parser'; "
                             "'email' is not a package", "--json"],
                            cwd=SANDBOX, capture_output=True, text=True, timeout=60,
                            env=_env())
    payload = json.loads(parsed.stdout)
    assert payload["kind"] == "missing-module" and payload["module"] == "email.parser"
