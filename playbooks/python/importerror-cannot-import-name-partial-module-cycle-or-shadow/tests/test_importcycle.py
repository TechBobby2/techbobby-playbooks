"""Unit tests for sandbox/importcycle.py and its fixture definitions."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import importcycle as ic  # noqa: E402
from cases import CASES, FIX_CASES  # noqa: E402

PARTIAL = ("ImportError: cannot import name 'A' from partially initialized module 'a' "
           "(most likely due to a circular import) (/app/a.py)")
ATTR = ("AttributeError: partially initialized module 'a' has no attribute 'A' "
        "(most likely due to a circular import)")
SHADOW = "ImportError: cannot import name 'SystemRandom' from 'random' (random.py)"
MISSING_NAME = "ImportError: cannot import name 'Nope' from 'a' (a.py)"
NO_MODULE = "ModuleNotFoundError: No module named 'pkg.nope'"


def test_parse_canonical_import_error():
    out = ic.parse_error(PARTIAL)
    assert out == {"kind": "circular-import", "exc": "ImportError", "name": "A",
                   "module": "a", "partial": True, "path": "/app/a.py"}


def test_parse_partial_without_path():
    out = ic.parse_error("ImportError: cannot import name 'A' from partially initialized "
                         "module 'a' (most likely due to a circular import)")
    assert out["path"] is None and out["partial"] is True and out["module"] == "a"


def test_parse_partial_dotted_module():
    line = ("ImportError: cannot import name 'A' from partially initialized module 'pkg.a' "
            "(most likely due to a circular import) (pkg/a.py)")
    out = ic.parse_error(line)
    assert out["module"] == "pkg.a" and out["path"] == "pkg/a.py"


def test_parse_attr_partial():
    out = ic.parse_error(ATTR)
    assert out["kind"] == "circular-import" and out["exc"] == "AttributeError"
    assert out["name"] == "A" and out["module"] == "a" and out["path"] is None


def test_parse_attr_submodule():
    out = ic.parse_error("AttributeError: cannot access submodule 'sub' of module 'pkg' "
                         "(most likely due to a circular import)")
    assert out["name"] == "sub" and out["module"] == "pkg" and out["partial"] is True


def test_parse_plain_attr():
    out = ic.parse_error("AttributeError: module 'a' has no attribute 'X'")
    assert out["kind"] == "missing-attribute" and out["partial"] is False


def test_parse_shadow_is_missing_name_no_hint():
    out = ic.parse_error(SHADOW)
    assert out["kind"] == "missing-name" and out["partial"] is False
    assert out["name"] == "SystemRandom" and out["module"] == "random"
    assert out["path"] == "random.py"


def test_parse_unknown_location():
    out = ic.parse_error("ImportError: cannot import name 'X' from 'M' (unknown location)")
    assert out["path"] == "unknown location" and out["kind"] == "missing-name"


def test_parse_module_not_found():
    out = ic.parse_error(NO_MODULE)
    assert out["kind"] == "missing-module" and out["name"] is None
    assert out["module"] == "pkg.nope"


def test_parse_module_not_found_package_shadow():
    line = ("ModuleNotFoundError: No module named 'email.parser'; "
            "'email' is not a package")
    out = ic.parse_error(line)
    assert out == {"kind": "missing-module", "exc": "ModuleNotFoundError",
                   "name": None, "module": "email.parser", "partial": False,
                   "path": None}
    assert ic.classify(line) == "missing-module"


def test_parse_path_with_parentheses():
    line = ("ImportError: cannot import name 'A' from partially initialized module 'a' "
            "(most likely due to a circular import) (/tmp/job (1)/a.py)")
    out = ic.parse_error(line)
    assert out["path"] == "/tmp/job (1)/a.py" and out["partial"] is True


def test_parse_windows_path_with_parentheses():
    line = ("ImportError: cannot import name 'A' from partially initialized module 'a' "
            "(most likely due to a circular import) (C:\\tmp\\job (1)\\a.py)")
    out = ic.parse_error(line)
    assert out["path"] == "C:\\tmp\\job (1)\\a.py"


def test_parse_pytest_prefixed_line():
    line = ("E   ImportError: cannot import name 'SystemRandom' from 'random' "
            "(random.py)")
    assert ic.parse_error(line)["name"] == "SystemRandom"


def test_parse_mixed_errors_uses_last_line():
    first = PARTIAL
    second = NO_MODULE
    assert ic.parse_error(first + "\n" + second)["kind"] == "missing-module"
    assert ic.parse_error(second + "\n" + first)["kind"] == "circular-import"


def test_parse_mixed_errors_with_non_import_last_line():
    with pytest.raises(ValueError, match="not an import error line"):
        ic.parse_error(PARTIAL + "\nValueError: boom")


@pytest.mark.parametrize("prefix", ["", "builtins.", "module_a."])
def test_parse_qualified_exception(prefix):
    line = prefix + SHADOW
    assert ic.parse_error(line)["name"] == "SystemRandom"


def test_parse_uses_last_line_of_traceback():
    text = "Traceback (most recent call last):\n  File \"main.py\", line 1\n" + PARTIAL
    assert ic.parse_error(text)["name"] == "A"


def test_parse_ignores_blank_lines_and_spaces():
    assert ic.parse_error("\n\n   " + PARTIAL + "   \n")["kind"] == "circular-import"


def test_parse_rejects_non_error():
    with pytest.raises(ValueError, match="not an import error line"):
        ic.parse_error("ValueError: boom")


def test_parse_rejects_empty():
    with pytest.raises(ValueError):
        ic.parse_error("   \n")


@pytest.mark.parametrize("line,expected", [
    (PARTIAL, "circular-import"), (ATTR, "circular-import"),
    (SHADOW, "missing-name"), (MISSING_NAME, "missing-name"),
    (NO_MODULE, "missing-module"), ("AttributeError: module 'a' has no attribute 'X'",
                                    "missing-attribute"),
])
def test_classify(line, expected):
    assert ic.classify(line) == expected


def test_classify_unknown():
    assert ic.classify("boom") == "unknown"
    assert ic.classify("OSError: [Errno 2]") == "unknown"
    assert ic.classify("") == "unknown"
    assert ic.classify("  \n\t ") == "unknown"


def test_classify_traceback_text():
    assert ic.classify("Traceback:\n" + ATTR) == "circular-import"


def test_top_level_absolute_imports():
    out = ic.top_level_imports("import os\nimport pkg.sub as s\nfrom b import B, C\n")
    assert out == [
        {"module": "os", "names": [], "form": "import", "lineno": 1},
        {"module": "pkg.sub", "names": [], "form": "import", "lineno": 2},
        {"module": "b", "names": ["B", "C"], "form": "from", "lineno": 3},
    ]


def test_top_level_relative_import():
    out = ic.top_level_imports("from .b import B\n", "pkg.a", False)
    assert out[0]["module"] == "pkg.b" and out[0]["names"] == ["B"]


def test_top_level_relative_package_init():
    out = ic.top_level_imports("from .b import B\n", "pkg", True)
    assert out[0]["module"] == "pkg.b"


def test_top_level_relative_two_levels():
    out = ic.top_level_imports("from ..c import C\n", "pkg.sub.a", False)
    assert out[0]["module"] == "pkg.c"


def test_top_level_from_dot_import_name():
    out = ic.top_level_imports("from . import a\n", "pkg.b", False)
    assert out[0]["module"] == "pkg" and out[0]["names"] == ["a"]


def test_top_level_from_dot_import_b():
    out = ic.top_level_imports("from . import b\n", "pkg.a", False)
    assert out[0]["module"] == "pkg" and out[0]["names"] == ["b"]


def test_skip_type_checking():
    source = ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from b import B\n"
              "from a import A\n")
    assert [row["module"] for row in ic.top_level_imports(source)] == ["typing", "a"]


def test_skip_typing_dot_type_checking():
    source = ("import typing\nif typing.TYPE_CHECKING:\n    from b import B\n")
    assert [row["module"] for row in ic.top_level_imports(source)] == ["typing"]


def test_skip_main_guard():
    source = "from a import A\nif __name__ == '__main__':\n    from b import B\n"
    assert [row["module"] for row in ic.top_level_imports(source)] == ["a"]


def test_skip_function_bodies_and_keep_class_bodies():
    source = ("def f():\n    import a\n\nclass K:\n    import b\n\nimport c\n")
    assert [row["module"] for row in ic.top_level_imports(source)] == ["b", "c"]


def test_class_body_method_import_still_skipped():
    source = "class K:\n    def m(self):\n        import a\n"
    assert ic.top_level_imports(source) == []


def test_type_checking_else_branch_counted():
    source = ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from x import X\n"
              "else:\n    from b import B\n")
    assert [row["module"] for row in ic.top_level_imports(source)] == ["typing", "b"]


def test_class_body_cycle_graph_and_runtime(tmp_path):
    files = CASES["class_body_cycle"]["files"]
    assert ic.find_cycle(ic.build_graph(files)) == ["a", "b", "a"]
    for rel, content in files.items():
        (tmp_path / rel).write_text(content)
    done = subprocess.run([sys.executable, *CASES["class_body_cycle"]["argv"]],
                          cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "partially initialized module 'a'" in done.stderr


def test_type_checking_else_cycle_graph_and_runtime(tmp_path):
    files = CASES["type_checking_else_cycle"]["files"]
    assert ic.find_cycle(ic.build_graph(files)) == ["a", "b", "a"]
    for rel, content in files.items():
        (tmp_path / rel).write_text(content)
    done = subprocess.run([sys.executable, *CASES["type_checking_else_cycle"]["argv"]],
                          cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "partially initialized module 'a'" in done.stderr


def test_parse_shadow_full_path():
    line = ("ImportError: cannot import name 'SystemRandom' from 'random' "
            "(/tmp/ic99-abc123/random.py)")
    out = ic.parse_error(line)
    assert out["kind"] == "missing-name" and out["module"] == "random"
    assert out["path"] == "/tmp/ic99-abc123/random.py"


def test_try_and_with_counted():
    source = ("try:\n    import a\nexcept ImportError:\n    import b\n"
              "with open('x'):\n    import c\n")
    assert [row["module"] for row in ic.top_level_imports(source)] == ["a", "b", "c"]


def test_build_graph_cycle():
    graph = ic.build_graph({"a.py": "from b import B\n", "b.py": "from a import A\n"})
    assert graph == {"a": ["b"], "b": ["a"]}


def test_build_graph_acyclic_chain():
    graph = ic.build_graph({"a.py": "from b import B\n", "b.py": "from c import C\n",
                            "c.py": "X = 1\n"})
    assert graph == {"a": ["b"], "b": ["c"], "c": []}


def test_build_graph_submodule_candidate():
    files = {"pkg/__init__.py": "from pkg import sub\n", "pkg/sub.py": "X = 1\n"}
    assert ic.build_graph(files) == {"pkg": ["pkg.sub"], "pkg.sub": []}


def test_build_graph_dotted_import_adds_parent_package():
    files = {"pkg/__init__.py": "from a import A\n", "pkg/sub.py": "X = 1\n",
             "a.py": "import pkg.sub\n\ndef A():\n    return 'A'\n"}
    graph = ic.build_graph(files)
    assert graph["a"] == ["pkg", "pkg.sub"]
    assert ic.find_cycle(graph) == ["a", "pkg", "a"]


def test_build_graph_from_dotted_import_adds_parent_package():
    files = {"pkg/__init__.py": "", "pkg/sub.py": "X = 1\n",
             "a.py": "from pkg.sub import X\n"}
    assert ic.build_graph(files)["a"] == ["pkg", "pkg.sub"]


def test_build_graph_ignores_external_modules():
    graph = ic.build_graph({"a.py": "import os\nfrom requests import get\n"})
    assert graph == {"a": []}


def test_build_graph_skips_self_edge():
    assert ic.build_graph({"a.py": "import a\n"}) == {"a": []}


def test_module_name_mapping():
    assert ic.module_name("a.py") == ("a", False)
    assert ic.module_name("pkg/__init__.py") == ("pkg", True)
    assert ic.module_name("pkg/sub/mod.py") == ("pkg.sub.mod", False)


def test_find_cycle_none():
    assert ic.find_cycle({"a": ["b"], "b": []}) == []


def test_find_cycle_two_nodes():
    assert ic.find_cycle({"a": ["b"], "b": ["a"]}) == ["a", "b", "a"]


def test_find_cycle_three_nodes():
    graph = {"a": ["b"], "b": ["c"], "c": ["a"]}
    assert ic.find_cycle(graph) == ["a", "b", "c", "a"]


def test_find_cycle_package_graph():
    files = {"pkg/__init__.py": "", "pkg/a.py": "from .b import B\n",
             "pkg/b.py": "from .a import A\n"}
    assert ic.find_cycle(ic.build_graph(files)) == ["pkg.a", "pkg.b", "pkg.a"]


def test_explain_without_graph():
    out = ic.explain(PARTIAL)
    assert out["cycle"] == [] and out["kind"] == "circular-import"


def test_explain_with_graph():
    graph = {"a": ["b"], "b": ["a"]}
    out = ic.explain(PARTIAL, graph)
    assert out["cycle"] == ["a", "b", "a"]
    assert "below the definition" in out["action"]


@pytest.mark.parametrize("line,word", [
    (PARTIAL, "move the import inside"), (SHADOW, "spelling"),
    (NO_MODULE, "sys.path"),
    ("AttributeError: module 'a' has no attribute 'X'", "version"),
])
def test_explain_action_per_kind(line, word):
    assert word in ic.explain(line)["action"]


def test_scan_folder(tmp_path):
    (tmp_path / "a.py").write_text("from b import B\n")
    (tmp_path / "b.py").write_text("from a import A\n")
    assert ic.find_cycle(ic.scan(str(tmp_path))) == ["a", "b", "a"]


def test_scan_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        ic.scan(str(tmp_path / "nope"))


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "importcycle.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=60)


def test_cli_no_args():
    done = run_cli()
    assert done.returncode == 0
    lines = done.stdout.strip().splitlines()
    assert len(lines) == 4 and lines[0].startswith("circular-import")


def test_cli_text_json():
    done = run_cli("--text", PARTIAL, "--json")
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["kind"] == "circular-import" and payload["name"] == "A"
    assert payload["path"] == "/app/a.py"


def test_cli_text_plain():
    done = run_cli("--text", ATTR)
    assert done.returncode == 0 and done.stdout.startswith("circular-import: AttributeError")


def test_cli_graph_cycle():
    done = run_cli("--graph", "demo/cycle")
    assert done.returncode == 0 and done.stdout.strip() == "cycle: a -> b -> a"


def test_cli_graph_chain():
    done = run_cli("--graph", "demo/chain")
    assert done.returncode == 0 and done.stdout.strip() == "no cycle"


def test_cli_graph_json():
    done = run_cli("--graph", "demo/cycle", "--json")
    assert json.loads(done.stdout)["cycle"] == ["a", "b", "a"]


def test_cli_bad_text():
    done = run_cli("--text", "boom")
    assert done.returncode == 2 and "not an import error line" in done.stderr


def test_cli_missing_dir():
    done = run_cli("--graph", "no-such-folder")
    assert done.returncode == 2 and "not a directory" in done.stderr


def test_cli_text_and_graph():
    done = run_cli("--text", PARTIAL, "--graph", "demo/cycle")
    assert done.returncode == 0 and "cycle: a -> b -> a" in done.stdout


def test_case_matrix_shape():
    assert len(CASES) == 26 and len(FIX_CASES) == 6
    assert all(spec["files"] and spec["argv"] for spec in CASES.values())
    assert all(name in CASES for name in FIX_CASES)


def test_samples_all_parse():
    for sample in ic.SAMPLES:
        assert ic.classify(sample) in ic.KINDS
