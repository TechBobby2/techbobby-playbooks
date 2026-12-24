"""The recurguard module: classification, the stack formula, report shape and the CLI."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest

import recurguard

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"


def test_c_limit_and_frame_constants():
    assert recurguard.C_LIMIT_X86_64 == 10000
    assert recurguard.REPR_LIST_BYTES_PER_LEVEL == 192
    assert recurguard.RESERVE_LEVELS == 30


@pytest.mark.parametrize("message, cause", [
    ("maximum recursion depth exceeded", "python-frames"),
    ("maximum recursion depth exceeded while getting the repr of an object", "repr-call"),
    ("maximum recursion depth exceeded while getting the str of an object", "str-call"),
    ("maximum recursion depth exceeded while decoding a JSON array from a unicode string",
     "json-decode-array"),
    ("maximum recursion depth exceeded while decoding a JSON object from a unicode string",
     "json-decode-object"),
    ("maximum recursion depth exceeded while encoding a JSON object", "json-encode"),
    ("maximum recursion depth exceeded while pickling an object", "pickle"),
    ("cannot set the recursion limit to 1 at the recursion depth 1: the limit is too low",
     "limit-too-low"),
    ("maximum recursion depth exceeded in comparison", "c-call-other"),
    ("maximum recursion depth exceeded in __instancecheck__", "c-call-other"),
    ("maximum recursion depth exceeded while calling a Python object", "c-call-other"),
    ("maximum recursion depth exceeded while processing _as_parameter_", "c-call-other"),
])
def test_classify_every_observed_message(message, cause):
    assert recurguard.classify(RecursionError(message)) == cause


def test_classify_non_recursion_returns_not_recursion():
    assert recurguard.classify(ValueError("x")) == "not-recursion"
    assert recurguard.classify(RuntimeError("maximum recursion depth exceeded")) == "not-recursion"


def test_classify_unknown_suffix_is_c_call_other():
    assert recurguard.classify(RecursionError("maximum recursion depth exceeded elsewhere")) \
        == "c-call-other"
    assert recurguard.classify(RecursionError("maximum recursion depth exceeded in comparison")) \
        == "c-call-other"


def test_classify_reproduced_unknown_suffixes():
    codes = {
        "in comparison": (
            "a=[]\nb=[]\nfor _ in range(9998):\n a=[a]; b=[b]\n"
            "try:\n a==b\nexcept RecursionError as e:\n print(str(e))"),
        "in __instancecheck__": (
            "import sys\nsys.setrecursionlimit(1000000)\nclass M(type):\n"
            " def __instancecheck__(cls, inst):\n  return isinstance(inst, cls)\n"
            "class C(metaclass=M): pass\n"
            "try:\n isinstance(1, C)\nexcept RecursionError as e:\n print(str(e))"),
        "while calling a Python object": (
            "import sys\nsys.setrecursionlimit(1000000)\nclass A:\n"
            " def __call__(self): return self()\n"
            "try:\n list(map(lambda _: A()(), [0]))\n"
            "except RecursionError as e:\n print(str(e))"),
    }
    for suffix, code in codes.items():
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              timeout=120)
        message = proc.stdout.strip().splitlines()[-1]
        assert message == "maximum recursion depth exceeded " + suffix, proc.stderr[-200:]
        assert recurguard.classify(RecursionError(message)) == "c-call-other"


def test_every_advice_has_a_cause():
    for cause in ["python-frames", "repr-call", "str-call", "json-decode-array",
                  "json-decode-object", "json-encode", "pickle", "c-call-other",
                  "c-call-no-suffix", "limit-too-low", "not-recursion"]:
        assert cause in recurguard.ADVICE
        assert recurguard.ADVICE[cause]


def test_failure_depth_none_for_unraised_exception():
    exc = RecursionError("maximum recursion depth exceeded")
    assert recurguard.failure_depth(exc) is None
    assert recurguard.classify(exc) == "python-frames"


def test_suffix_less_c_limit_uses_failure_depth():
    codes = {
        "__lt__": (
            "import sys\nsys.setrecursionlimit(LIMIT)\n"
            "class A:\n    def __lt__(self, other):\n        return self < other\n"
            "try:\n    A() < A()\nexcept RecursionError as exc:\n"
            "    print(recurguard.failure_depth(exc), recurguard.classify(exc))\n"),
        "__getattr__": (
            "import sys\nsys.setrecursionlimit(LIMIT)\n"
            "class B:\n    def __getattr__(self, name):\n        return getattr(self, name)\n"
            "try:\n    B().x\nexcept RecursionError as exc:\n"
            "    print(recurguard.failure_depth(exc), recurguard.classify(exc))\n"),
    }
    expected = {"__lt__": "3333 c-call-no-suffix", "__getattr__": "4999 c-call-no-suffix"}
    for name, body in codes.items():
        prefix = f"import sys\nsys.path.insert(0, {str(SANDBOX)!r})\nimport recurguard\n"
        high = subprocess.run([sys.executable, "-c", prefix + body.replace("LIMIT", "1000000")],
                              capture_output=True, text=True, timeout=120)
        assert high.stdout.strip() == expected[name], (name, high.stderr[-200:])
        default = subprocess.run([sys.executable, "-c", prefix + body.replace("LIMIT", "1000")],
                                 capture_output=True, text=True, timeout=120)
        assert default.stdout.strip() == "1000 python-frames", (name, default.stderr[-200:])


def test_explain_reports_failure_depth():
    def probe(n=0):
        return probe(n + 1)

    try:
        probe()
    except RecursionError as exc:
        seen = {}
        seen["depth"] = recurguard.failure_depth(exc)
        seen["line"] = recurguard.explain(exc)
        seen["report"] = recurguard.diagnose(exc)
    assert seen["depth"] == sys.getrecursionlimit()
    assert seen["report"]["failure_depth"] == seen["depth"]
    assert seen["report"]["cause"] == "python-frames"
    assert seen["line"].startswith(
        f"RecursionError [python-frames] python {seen['depth']}/")


def test_explain_falls_back_to_caller_depth_without_traceback():
    line = recurguard.explain(RecursionError("maximum recursion depth exceeded"))
    assert line.startswith("RecursionError [python-frames] python ")
    assert f"/{sys.getrecursionlimit()} " in line


def test_depth_now_counts_caller_frames():
    shallow = recurguard.depth_now()

    def deeper(n):
        if n == 0:
            return recurguard.depth_now()
        return deeper(n - 1)

    assert deeper(20) == shallow + 21


def test_repr_list_estimate_formula_and_cap():
    budget = recurguard.repr_list_estimate(524288)
    assert budget["stack_bytes"] == 524288
    assert budget["repr_list_depth_estimate"] == 524288 // 192 - 30 == 2700
    assert budget["c_limit"] == 10000
    assert budget["reaches_c_limit_estimate"] is False
    assert budget["stack_for_c_limit_bytes_estimate"] == (10000 + 30) * 192 == 1925760


def test_repr_list_estimate_2m_reaches_c_limit():
    budget = recurguard.repr_list_estimate(2097152)
    assert budget["repr_list_depth_estimate"] == 2097152 // 192 - 30 == 10892
    assert budget["reaches_c_limit_estimate"] is True


def test_repr_list_estimate_matches_recorded_boundaries():
    for stack, boundary in ((32768, 141), (65536, 311), (131072, 653), (262144, 1335),
                            (524288, 2701), (1048576, 5431)):
        safe = recurguard.repr_list_estimate(stack)["repr_list_depth_estimate"]
        assert abs(safe - boundary) <= 1, (stack, safe, boundary)


def test_repr_list_estimate_default_uses_main_stack():
    budget = recurguard.repr_list_estimate()
    assert budget["stack_bytes"] > 0
    assert budget["repr_list_depth_estimate"] == budget["stack_bytes"] // 192 - 30


def test_limit_effect_never_bounds_c_recursion():
    low = recurguard.limit_effect(100000, 524288)
    assert low["requested_python_limit"] == 100000
    assert low["bounds_c_recursion"] is False
    assert low["repr_list_depth_estimate"] == 2700
    high = recurguard.limit_effect(100000, 2097152)
    assert high["bounds_c_recursion"] is False
    assert high["repr_list_depth_estimate"] == 10892
    assert recurguard.limit_effect(500, 524288)["requested_python_limit"] == 500
    assert recurguard.limit_effect(0, 524288)["requested_python_limit"] == 0


def test_diagnose_report_fields():
    exc = RecursionError("maximum recursion depth exceeded while getting the repr of an object")
    report = recurguard.diagnose(exc)
    assert report["cause"] == "repr-call"
    assert report["python_limit"] == sys.getrecursionlimit()
    assert report["python_depth"] >= 1
    assert report["c_limit"] == 10000
    assert report["advice"] == recurguard.ADVICE["repr-call"]
    json.dumps(report)


def test_explain_is_one_line_with_cause():
    line = recurguard.explain(RecursionError("maximum recursion depth exceeded"))
    assert "\n" not in line
    assert line.startswith("RecursionError [python-frames] python ")
    assert "plain-repr " in line
    assert recurguard.ADVICE["python-frames"] in line


def test_cli_plain_and_json():
    plain = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py")],
                           capture_output=True, text=True, cwd=SANDBOX)
    assert plain.returncode == 0
    assert "python limit 1000" in plain.stdout
    assert "plain-repr depth estimate" in plain.stdout
    as_json = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py"), "--json"],
                             capture_output=True, text=True, cwd=SANDBOX)
    assert as_json.returncode == 0
    data = json.loads(as_json.stdout)
    assert data["cause"] == "python-frames"
    assert data["headroom"] == data["python_limit"] - data["python_depth"]


def test_cli_message_option_and_low_headroom_exit():
    high = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py"), "--message",
                           "maximum recursion depth exceeded while pickling an object"],
                          capture_output=True, text=True, cwd=SANDBOX)
    assert high.returncode == 0
    assert "cause: pickle -" in high.stdout
    low = subprocess.run(
        [sys.executable, "-c",
         f"import sys; sys.path.insert(0, {str(SANDBOX)!r}); import recurguard; "
         "sys.setrecursionlimit(50); raise SystemExit(recurguard.main([]))"],
        capture_output=True, text=True, cwd=SANDBOX)
    assert low.returncode == 1
    assert "headroom 47" in low.stdout
