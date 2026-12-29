"""The module layouts used by the probes and by the zip reproduction test.

Every case is a small folder of files and one argv. A probe writes the files to a fresh
temporary directory, runs the interpreter there, and records stdout, stderr and the exit
code. Nothing here imports the fixtures; they run in a child process.
"""
from __future__ import annotations

CYCLE_A = "from b import B\n\n\ndef A():\n    return 'A'\n"
CYCLE_B = "from a import A\n\n\ndef B():\n    return 'B'\n"

CASES: dict[str, dict] = {
    "from_cycle_a": {
        "files": {"a.py": CYCLE_A, "b.py": CYCLE_B},
        "argv": ["-c", "import a"],
    },
    "from_cycle_b": {
        "files": {"a.py": CYCLE_A, "b.py": CYCLE_B},
        "argv": ["-c", "import b"],
    },
    "attr_cycle": {
        "files": {
            "a.py": "import b\n\n\ndef A():\n    return 'A'\n\n\nX = 1\n",
            "b.py": "import a\n\nY = a.A()\n",
        },
        "argv": ["-c", "import a"],
    },
    "plain_import_cycle": {
        "files": {
            "a.py": "import b\n\n\ndef A():\n    return 'A'\n",
            "b.py": "import a\n\n\ndef B():\n    return 'B'\n",
        },
        "argv": ["-c", "import a; print(a.A(), a.b.B())"],
    },
    "pkg_init_from": {
        "files": {
            "pkg/__init__.py": "from pkg.sub import value\n",
            "pkg/sub.py": "from pkg import other\n\nvalue = 1\n",
        },
        "argv": ["-c", "import pkg"],
    },
    "relative_from": {
        "files": {
            "pkg/__init__.py": "",
            "pkg/a.py": "from .b import B\n\n\ndef A():\n    return 'A'\n",
            "pkg/b.py": "from .a import A\n\n\ndef B():\n    return 'B'\n",
        },
        "argv": ["-c", "import pkg.a"],
    },
    "relative_import_ok": {
        "files": {
            "pkg/__init__.py": "",
            "pkg/a.py": "from .b import B\n\n\ndef A():\n    return 'A'\n",
            "pkg/b.py": "from . import a\n\n\ndef B():\n    return 'B'\n",
        },
        "argv": ["-c", "import pkg.a; from pkg import b; print(pkg.a.A(), b.B())"],
    },
    "shadow_random": {
        "files": {"random.py": "import secrets\n", "main.py": "import secrets\n"},
        "argv": ["main.py"],
    },
    "shadow_typing": {
        "files": {"typing.py": "import asyncio\n", "main.py": "import asyncio\n"},
        "argv": ["main.py"],
    },
    "shadow_json": {
        "files": {"json.py": "import logging\n", "main.py": "from json import loads\n"},
        "argv": ["main.py"],
    },
    "shadow_email": {
        "files": {"email.py": "import http.client\n", "main.py": "import http.client\n"},
        "argv": ["main.py"],
    },
    "missing_name": {
        "files": {"a.py": "X = 1\n"},
        "argv": ["-c", "from a import Nope"],
    },
    "missing_module": {
        "files": {"a.py": "X = 1\n"},
        "argv": ["-c", "import nope"],
    },
    "missing_submodule": {
        "files": {"pkg/__init__.py": "", "pkg/a.py": "X = 1\n"},
        "argv": ["-c", "import pkg.nope"],
    },
    "star_cycle": {
        "files": {
            "a.py": "from b import *\n\nA = 1\n",
            "b.py": "from a import *\n\nB = 2\n",
            "main.py": ("import a, b\n"
                        "print(sorted(k for k in vars(a) if not k.startswith('_')))\n"
                        "print(sorted(k for k in vars(b) if not k.startswith('_')))\n"),
        },
        "argv": ["main.py"],
    },
    "star_all_cycle": {
        "files": {
            "a.py": "__all__ = ['A']\nfrom b import *\n\nA = 1\n",
            "b.py": "__all__ = ['B']\nfrom a import *\n\nB = 2\n",
        },
        "argv": ["-c", "import a"],
    },
    "main_reexec": {
        "files": {
            "a.py": "print('a', __name__)\nimport b\n\n\ndef A():\n    return 'A'\n",
            "b.py": "print('b', __name__)\nimport a\n",
        },
        "argv": ["a.py"],
    },
    "importlib_cycle": {
        "files": {
            "a.py": ("import importlib\n\nb = importlib.import_module('b')\n\n\n"
                     "def A():\n    return 'A'\n"),
            "b.py": CYCLE_B,
        },
        "argv": ["-c", "import a"],
    },
    "class_body_cycle": {
        "files": {
            "a.py": "class Holder:\n    from b import B\n",
            "b.py": "from a import Holder\n",
        },
        "argv": ["-c", "import a"],
    },
    "type_checking_else_cycle": {
        "files": {
            "a.py": ("from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    pass\n"
                     "else:\n    from b import B\n"),
            "b.py": "from a import A\n",
        },
        "argv": ["-c", "import a"],
    },
    "try_swallow": {
        "files": {
            "a.py": ("def A():\n    return 'A'\n\n\ntry:\n    from b import B\n"
                     "except ImportError:\n    B = None\n"),
            "b.py": CYCLE_B,
        },
        "argv": ["-c", "import a; print(a.A(), a.B())"],
    },
    "deferred_fix": {
        "files": {
            "a.py": ("def A():\n    return 'A'\n\n\ndef get_b():\n    from b import B\n"
                     "    return B()\n"),
            "b.py": "from a import A\n\n\ndef B():\n    return A() + '->B'\n",
        },
        "argv": ["-c", "import a; print(a.get_b())"],
    },
    "bottom_fix": {
        "files": {
            "a.py": "def A():\n    return 'A'\n\n\nfrom b import B\n",
            "b.py": CYCLE_B,
        },
        "argv": ["-c", "import a; print(a.A(), a.B())"],
    },
    "typing_fix": {
        "files": {
            "a.py": ("from __future__ import annotations\nfrom typing import TYPE_CHECKING\n\n"
                     "if TYPE_CHECKING:\n    from b import B\n\n\ndef A() -> 'B':\n"
                     "    return 'A'\n"),
            "b.py": "from a import A\n\n\ndef B():\n    return A()\n",
        },
        "argv": ["-c", "import b; print(b.B())"],
    },
    "third_module_fix": {
        "files": {
            "c.py": "def C():\n    return 'C'\n",
            "a.py": "from c import C\n\n\ndef A():\n    return C()\n",
            "b.py": "from a import A\n\n\ndef B():\n    return A()\n",
        },
        "argv": ["-c", "import b; print(b.B())"],
    },
    "getattr_fix": {
        "files": {
            "pkg/__init__.py": ("def __getattr__(name):\n    if name == 'other':\n"
                                "        return 1\n    raise AttributeError(name)\n\n\n"
                                "from pkg.sub import value\n"),
            "pkg/sub.py": "from pkg import other\n\nvalue = other + 1\n",
        },
        "argv": ["-c", "import pkg; print(pkg.value, pkg.sub.other)"],
    },
}

# The six cases that change the failing `from_cycle_a` layout into a layout that runs.
FIX_CASES = ["deferred_fix", "bottom_fix", "typing_fix", "third_module_fix",
             "getattr_fix", "try_swallow"]

SUCCESS_CASES = [name for name in CASES if name not in
                 ("from_cycle_a", "from_cycle_b", "attr_cycle", "pkg_init_from",
                  "relative_from", "shadow_random", "shadow_typing", "shadow_json",
                  "shadow_email", "missing_name", "missing_module", "missing_submodule",
                  "star_all_cycle", "importlib_cycle", "class_body_cycle",
                  "type_checking_else_cycle")]
