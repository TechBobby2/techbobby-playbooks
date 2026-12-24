"""A live re-run of the recorded boundaries: every depth and message is reproduced now."""
from __future__ import annotations

import json
import pathlib
import platform
import resource
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
HOST = json.loads((ROOT / "results" / "01_host.json").read_text(encoding="utf-8"))


def on_recorded_host() -> bool:
    """The exact stack boundaries in results/ belong to the recorded host only.

    A runner with another kernel, another build of 3.12.16 or another stack limit has its
    own C stack frames; the live tests then check the direction (safe depth, SIGSEGV
    depth) instead of the recorded cell.
    """
    soft, _hard = resource.getrlimit(resource.RLIMIT_STACK)
    return (platform.release() == HOST["kernel"]
            and platform.python_version() == HOST["python"]
            and soft == HOST["stack_soft_bytes"])


def run_py(code: str, args: tuple = (), stack_kb: int | None = None, timeout: float = 120):
    if stack_kb is None:
        return subprocess.run([sys.executable, *args, "-c", code], capture_output=True,
                              text=True, timeout=timeout)
    quoted = code.replace("'", "'\"'\"'")
    arg_line = " ".join(args)
    shell = f"ulimit -s {stack_kb}; exec {sys.executable} {arg_line} -c '{quoted}'"
    return subprocess.run(["bash", "-c", shell], capture_output=True, text=True, timeout=timeout)


def last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    raise AssertionError("no JSON line in stdout")


def depth_probe(limit: int | None) -> dict:
    code = (
        "import json, sys\n"
        f"LIMIT = {limit or 0}\n"
        "if LIMIT:\n    sys.setrecursionlimit(LIMIT)\n"
        "def probe(n=0):\n"
        "    try:\n        return probe(n + 1)\n"
        "    except RecursionError as exc:\n        return n, str(exc)\n"
        "deepest, message = probe()\n"
        "print(json.dumps({'limit': sys.getrecursionlimit(), 'deepest': deepest, "
        "'message': message}))\n")
    return last_json(run_py(code).stdout)


def test_python_limit_default_and_raised():
    assert depth_probe(None) == {"limit": 1000, "deepest": 998,
                                 "message": "maximum recursion depth exceeded"}
    assert depth_probe(10)["deepest"] == 8
    assert depth_probe(10000)["deepest"] == 9998


def test_raises_refuse_a_limit_at_current_depth():
    code = ("import json, sys\n"
            "out = {}\n"
            "try:\n    sys.setrecursionlimit(1)\n    out['ok'] = True\n"
            "except Exception as exc:\n    out = {'ok': False, 'type': type(exc).__name__, "
            "'message': str(exc)}\nprint(json.dumps(out))\n")
    data = last_json(run_py(code).stdout)
    assert data["type"] == "RecursionError"
    assert data["message"] == (
        "cannot set the recursion limit to 1 at the recursion depth 1: the limit is too low")
    low = ("import json, sys\nout = {}\n"
           "try:\n    sys.setrecursionlimit(0)\n"
           "except Exception as exc:\n    out = {'type': type(exc).__name__, "
           "'message': str(exc)}\nprint(json.dumps(out))\n")
    data = last_json(run_py(low).stdout)
    assert data == {"type": "ValueError", "message": "recursion limit must be greater or equal than 1"}


def test_thread_limit_is_fresh_and_three_frames_lower():
    code = ("import json, threading\nout = {}\n"
            "def probe(n=0):\n    try:\n        return probe(n + 1)\n"
            "    except RecursionError as exc:\n        return n\n"
            "def worker():\n    out['deepest'] = probe()\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\n"
            "print(json.dumps(out))\n")
    assert last_json(run_py(code).stdout) == {"deepest": 995}


def test_repr_and_str_boundary():
    def at(depth: int, call: str) -> dict:
        code = (f"import json\na = []\nfor _ in range({depth}):\n    a = [a]\n"
                "try:\n"
                f"    RESULT = len({call}(a))\n"
                "    out = {'ok': True, 'length': RESULT}\n"
                "except Exception as exc:\n"
                "    out = {'ok': False, 'type': type(exc).__name__, 'message': str(exc)}\n"
                "print(json.dumps(out))\n")
        return last_json(run_py(code).stdout)

    assert at(9996, "repr")["ok"] is True
    fail = at(9997, "repr")
    assert fail["type"] == "RecursionError"
    assert fail["message"] == "maximum recursion depth exceeded while getting the repr of an object"
    assert at(9997, "str")["message"] == fail["message"]


def test_json_boundaries():
    def decode(depth: int, kind: str) -> dict:
        maker = ("s = '[' * DEPTH + ']' * DEPTH" if kind == "array"
                 else "s = '{\"a\":' * DEPTH + '1' + '}' * DEPTH")
        code = ("import json\n"
                f"DEPTH = {depth}\n" + maker + "\n"
                "try:\n    RESULT = json.loads(s)\n    out = {'ok': True}\n"
                "except Exception as exc:\n"
                "    out = {'ok': False, 'type': type(exc).__name__, 'message': str(exc)}\n"
                "print(json.dumps(out))\n")
        return last_json(run_py(code).stdout)

    assert decode(9997, "array")["ok"] is True
    assert decode(9998, "array")["message"] == (
        "maximum recursion depth exceeded while decoding a JSON array from a unicode string")
    assert decode(9997, "object")["ok"] is True
    assert decode(9998, "object")["message"] == (
        "maximum recursion depth exceeded while decoding a JSON object from a unicode string")


def test_json_dumps_pickle_and_deepcopy_boundaries():
    def nested_call(depth: int, call: str, limit: int | None = None) -> dict:
        code = ("import copy, json, pickle, sys\n"
                + (f"sys.setrecursionlimit({limit})\n" if limit else "")
                + f"a = []\nfor _ in range({depth}):\n    a = [a]\n"
                "try:\n"
                f"    {call}\n    out = {{'ok': True}}\n"
                "except Exception as exc:\n"
                "    out = {'ok': False, 'type': type(exc).__name__, 'message': str(exc)}\n"
                "print(json.dumps(out))\n")
        return last_json(run_py(code).stdout)

    assert nested_call(9996, "json.dumps(a)")["ok"] is True
    assert nested_call(9997, "json.dumps(a)")["message"] == (
        "maximum recursion depth exceeded while encoding a JSON object")
    assert nested_call(4998, "pickle.dumps(a)")["ok"] is True
    assert nested_call(4999, "pickle.dumps(a)")["message"] == (
        "maximum recursion depth exceeded while pickling an object")
    assert nested_call(498, "copy.deepcopy(a)")["ok"] is True
    fail = nested_call(499, "copy.deepcopy(a)")
    assert fail["message"] == "maximum recursion depth exceeded"
    assert nested_call(4998, "copy.deepcopy(a)", 10000)["ok"] is True
    assert nested_call(4999, "copy.deepcopy(a)", 10000)["message"] == (
        "maximum recursion depth exceeded")


def test_c_limit_ignores_raised_python_limit():
    code = ("import json, sys\nsys.setrecursionlimit(1000000)\n"
            "a = []\nfor _ in range(9997):\n    a = [a]\n"
            "try:\n    repr(a)\n    out = {'ok': True}\n"
            "except RecursionError as exc:\n"
            "    out = {'ok': False, 'message': str(exc)}\nprint(json.dumps(out))\n")
    data = last_json(run_py(code).stdout)
    assert data["ok"] is False
    assert data["message"] == "maximum recursion depth exceeded while getting the repr of an object"


def test_thread_stack_boundary_64k_is_sigsegv():
    code = ("import threading\nthreading.stack_size(65536)\nDEPTH = {depth}\n"
            "def worker():\n    a = []\n    for _ in range(DEPTH):\n        a = [a]\n"
            "    print(len(repr(a)))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    ok_depth = 311 if on_recorded_host() else 100
    crash_depth = 312 if on_recorded_host() else 4000
    ok = run_py(code.format(depth=ok_depth))
    assert ok.returncode == 0
    assert int(ok.stdout.splitlines()[0]) > 2 * ok_depth
    crash = run_py(code.format(depth=crash_depth))
    assert crash.returncode == -11


def test_pure_python_in_32k_thread_reaches_49995():
    code = ("import json, sys, threading\nthreading.stack_size(32768)\nLIMIT = 50000\n"
            "def worker():\n    sys.setrecursionlimit(LIMIT)\n"
            "    def probe(n=0):\n        try:\n            return probe(n + 1)\n"
            "        except RecursionError:\n            return n\n"
            "    print(json.dumps({'deepest': probe(), 'limit': sys.getrecursionlimit()}))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\n")
    proc = run_py(code)
    assert proc.returncode == 0
    assert last_json(proc.stdout) == {"deepest": 49995, "limit": 50000}


def test_2m_thread_reaches_recursion_error_without_signal():
    code = ("import threading\nthreading.stack_size(2097152)\nDEPTH = 9997\n"
            "def worker():\n    a = []\n    for _ in range(DEPTH):\n        a = [a]\n"
            "    repr(a)\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    proc = run_py(code)
    assert proc.returncode == 0
    assert "RecursionError: maximum recursion depth exceeded while getting the repr of an object" \
        in proc.stderr
    assert "Exception in thread Thread-1" in proc.stderr


def test_main_thread_ulimit_512_crashes_with_faulthandler_line():
    code = ("a = []\nfor _ in range(5000):\n    a = [a]\nprint(len(repr(a)))\n")
    proc = run_py(code, args=("-X", "faulthandler"), stack_kb=512)
    assert proc.returncode == -11
    assert proc.stderr.splitlines()[0] == "Fatal Python error: Segmentation fault"
    thread_code = ("import threading\nthreading.stack_size(65536)\nDEPTH = 1000\n"
                   "def worker():\n    a = []\n    for _ in range(DEPTH):\n        a = [a]\n"
                   "    print(len(repr(a)))\n"
                   "t = threading.Thread(target=worker)\nt.start(); t.join()\n")
    other = run_py(thread_code, args=("-X", "faulthandler"))
    assert other.returncode == -11
    assert other.stderr == ""


def test_del_ignored_and_thread_uncaught_exit_zero():
    code = ("import json, sys\nsys.setrecursionlimit(200)\n"
            "class A:\n    def __del__(self):\n        self.__del__()\n"
            "a = A()\ndel a\nprint(json.dumps({'parent_finished': True}))\n")
    proc = run_py(code)
    assert proc.returncode == 0
    assert "Exception ignored in" in proc.stderr
    assert "RecursionError: maximum recursion depth exceeded" in proc.stderr
    thread = ("import json, threading\n"
              "def probe(n=0):\n    return probe(n + 1)\n"
              "def worker():\n    probe()\n"
              "t = threading.Thread(target=worker, name='probe')\nt.start(); t.join()\n"
              "print(json.dumps({'parent_finished': True}))\n")
    proc = run_py(thread)
    assert proc.returncode == 0
    assert proc.stderr.splitlines()[0] == "Exception in thread probe:"


def test_uncaught_traceback_is_capped_and_compressed():
    code = ("import sys\nsys.setrecursionlimit({limit})\n"
            "def probe():\n    return probe()\nprobe()\n")
    proc = run_py(code.format(limit=1000))
    assert proc.returncode == 1
    assert len(proc.stderr.splitlines()) == 7
    assert "[Previous line repeated 996 more times]" in proc.stderr
    proc = run_py(code.format(limit=5000))
    assert proc.returncode == 1
    assert len(proc.stderr.splitlines()) == 6
    assert "[Previous line repeated 997 more times]" in proc.stderr
    caught = ("import sys, traceback\nsys.setrecursionlimit(5000)\n"
              "def probe():\n    return probe()\n"
              "try:\n    probe()\nexcept RecursionError as exc:\n"
              "    frames = len(traceback.extract_tb(exc.__traceback__))\n"
              "    text = ''.join(traceback.format_exception(exc))\n"
              "    print(frames, len(text.splitlines()))\n")
    proc = run_py(caught)
    assert proc.stdout.strip() == "5000 7"


def test_cli_outputs_match_the_recorded_examples():
    proc = subprocess.run([sys.executable, str(SANDBOX / "recurguard.py"), "--json"],
                          capture_output=True, text=True, cwd=SANDBOX)
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["cause"] == "python-frames"
    assert data["python_depth"] == 3
    assert data["headroom"] == 997
    assert data["c_limit"] == 10000
    soft, _hard = resource.getrlimit(resource.RLIMIT_STACK)
    assert data["repr_list_depth_estimate"] == soft // 192 - 30
    if on_recorded_host():
        assert data["repr_list_depth_estimate"] == 43660


def test_json_loads_thread_stack_64k_boundary():
    code = ("import json, threading\nthreading.stack_size(65536)\nDEPTH = {depth}\n"
            "def worker():\n    print(len(json.loads('[' * DEPTH + ']' * DEPTH)))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    ok_depth = 417 if on_recorded_host() else 100
    crash_depth = 418 if on_recorded_host() else 4000
    ok = run_py(code.format(depth=ok_depth))
    assert ok.returncode == 0
    assert ok.stdout.splitlines()[-1] == "parent"
    crash = run_py(code.format(depth=crash_depth))
    assert crash.returncode == -11
    assert crash.stderr == ""

def test_low_python_limit_does_not_stop_deep_repr():
    code = ("import sys, threading\nthreading.stack_size(524288)\nLIMIT = 100\nDEPTH = 5000\n"
            "def worker():\n    sys.setrecursionlimit(LIMIT)\n    a = []\n"
            "    for _ in range(DEPTH):\n        a = [a]\n    print(len(repr(a)))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\n")
    crash = run_py(code)
    assert crash.returncode == -11
    ok = run_py(code.replace("DEPTH = 5000", "DEPTH = 200"))
    assert ok.returncode == 0


def test_pure_python_90k_in_512k_thread():
    code = ("import json, sys, threading\nthreading.stack_size(524288)\n"
            "def worker():\n    sys.setrecursionlimit(90000)\n"
            "    def probe(n=0):\n        try:\n            return probe(n + 1)\n"
            "        except RecursionError:\n            return n\n"
            "    print(json.dumps({'deepest': probe()}))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\n")
    proc = run_py(code)
    assert proc.returncode == 0
    assert last_json(proc.stdout) == {"deepest": 89995}


def test_default_thread_inherits_ulimit_512():
    code = ("import threading\nDEPTH = {depth}\n"
            "def worker():\n    a = []\n    for _ in range(DEPTH):\n        a = [a]\n"
            "    print(len(repr(a)))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    crash_depth = 2702 if on_recorded_host() else 5000
    ok_depth = 2701 if on_recorded_host() else 200
    crashed = run_py(code.format(depth=crash_depth), stack_kb=512)
    assert crashed.returncode == -11
    ok = run_py(code.format(depth=ok_depth), stack_kb=512)
    assert ok.returncode == 0
    free = run_py(code.format(depth=9997))
    assert free.returncode == 0
    assert "maximum recursion depth exceeded while getting the repr of an object" in free.stderr


def test_faulthandler_worker_altstack_control():
    code = ("import ctypes, json, sys, threading\n"
            "libc = ctypes.CDLL(None)\n"
            "class stack_t(ctypes.Structure):\n"
            "    _fields_ = [('ss_sp', ctypes.c_void_p), ('ss_flags', ctypes.c_int),\n"
            "                ('ss_size', ctypes.c_size_t)]\n"
            "libc.sigaltstack.argtypes = [ctypes.POINTER(stack_t), ctypes.POINTER(stack_t)]\n"
            "libc.malloc.restype = ctypes.c_void_p\nlibc.malloc.argtypes = [ctypes.c_size_t]\n"
            "INSTALL = len(sys.argv) > 1\n"
            "threading.stack_size(65536)\n"
            "def worker():\n"
            "    if INSTALL:\n"
            "        buffer = libc.malloc(65536)\n"
            "        libc.sigaltstack(ctypes.byref(stack_t(ctypes.c_void_p(buffer), 0, 65536)), None)\n"
            "    a = []\n    for _ in range(1000):\n        a = [a]\n    print(len(repr(a)))\n"
            "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    plain = subprocess.run([sys.executable, "-X", "faulthandler", "-c", code],
                           capture_output=True, text=True, timeout=120)
    assert plain.returncode == -11
    assert plain.stderr == ""
    control = subprocess.run([sys.executable, "-X", "faulthandler", "-c", code, "install"],
                             capture_output=True, text=True, timeout=120)
    assert control.returncode == -11
    assert control.stderr.splitlines()[0] == "Fatal Python error: Segmentation fault"
    assert "Current thread" in control.stderr


def test_suffix_less_c_limit_is_a_fixed_depth():
    prefix = (f"import json, sys\nsys.path.insert(0, {str(SANDBOX)!r})\nimport recurguard\n"
              "sys.setrecursionlimit(LIMIT)\n")
    lt = prefix + ("class A:\n    def __lt__(self, other):\n        return self < other\n"
                   "try:\n    A() < A()\nexcept RecursionError as exc:\n"
                   "    print(json.dumps({'depth': recurguard.failure_depth(exc), "
                   "'cause': recurguard.classify(exc), 'message': str(exc)}))\n")
    attr = prefix + ("class B:\n    def __getattr__(self, name):\n        return getattr(self, name)\n"
                     "try:\n    B().x\nexcept RecursionError as exc:\n"
                     "    print(json.dumps({'depth': recurguard.failure_depth(exc), "
                     "'cause': recurguard.classify(exc), 'message': str(exc)}))\n")
    for code, depth in ((lt, 3333), (attr, 4999)):
        low = last_json(run_py(code.replace("LIMIT", "20000")).stdout)
        high = last_json(run_py(code.replace("LIMIT", "1000000")).stdout)
        expected = {"depth": depth, "cause": "c-call-no-suffix",
                    "message": "maximum recursion depth exceeded"}
        assert low == high == expected
    at_default = last_json(run_py(lt.replace("LIMIT", "1000")).stdout)
    assert at_default == {"depth": 1000, "cause": "python-frames",
                          "message": "maximum recursion depth exceeded"}


def test_sorted_key_self_recursion_overflows_big_stacks():
    main = ("import sys\nLIMIT = {limit}\nsys.setrecursionlimit(LIMIT)\n"
            "def key(x):\n    return sorted([x], key=key)\n"
            "try:\n    sorted([0], key=key)\n"
            "except RecursionError:\n    print('caught')\n")
    thread = ("import sys, threading\nthreading.stack_size({stack})\nLIMIT = {limit}\n"
              "def key(x):\n    return sorted([x], key=key)\n"
              "def worker():\n    sys.setrecursionlimit(LIMIT)\n"
              "    try:\n        sorted([0], key=key)\n"
              "    except RecursionError:\n        print('caught')\n"
              "t = threading.Thread(target=worker)\nt.start(); t.join()\nprint('parent')\n")
    assert run_py(main.format(limit=20000)).returncode == -11
    assert run_py(main.format(limit=1500)).returncode == 0
    assert run_py(thread.format(stack=2097152, limit=1000)).returncode == -11
    assert run_py(thread.format(stack=2097152, limit=400)).returncode == 0
    assert run_py(thread.format(stack=8388608, limit=1000)).returncode == 0
