#!/usr/bin/env python3
"""What the exception carries and which test picks out a shadow.

Seven layouts run a small script that catches the import error and prints the exception class,
`err.name`, `err.path`, `sys.path[0]`, whether `err.name in sys.stdlib_module_names`, whether
the top-level name `err.name.partition('.')[0]` is in the same set, whether the message ends
`is not a package`, whether `err.path` sits inside the project folder
(`os.path.commonpath`), and the origin `importlib.util.find_spec(err.name)` reports, five
times each in a fresh temporary folder.

The three shapes that matter are a from-import cycle, a shadowed standard library module
(random.py) and a missing name in a local module (from a import Nope); the package shadow
(email.py, from email.parser import Parser), a missing name in a real standard library
module (from random import Nope), a missing module and the attribute cycle are recorded
beside them.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "10_attrs.json"
RUNS = 5

CYCLE_A = "from b import B\n\n\ndef A():\n    return 'A'\n"
CYCLE_B = "from a import A\n\n\ndef B():\n    return 'B'\n"
ATTR_A = "import b\n\n\ndef A():\n    return 'A'\n"
ATTR_B = "import a\n\nY = a.A()\n"

IMPORT_PROBE = (
    "import importlib.util\n"
    "import os\n"
    "import sys\n\n"
    "project_dir = os.getcwd()\n"
    "name = None\n"
    "path = None\n"
    "top = None\n"
    "not_a_package = False\n"
    "try:\n"
    "    {stmt}\n"
    "except ImportError as err:\n"
    "    print('class', type(err).__name__)\n"
    "    name = err.name\n"
    "    path = err.path\n"
    "    not_a_package = str(err).endswith('is not a package')\n"
    "    print('name', name)\n"
    "    print('path', path)\n"
    "print('sys_path0', sys.path[0])\n"
    "spec = None\n"
    "if isinstance(name, str):\n"
    "    top = name.partition('.')[0]\n"
    "    try:\n"
    "        spec = importlib.util.find_spec(name)\n"
    "    except ImportError:\n"
    "        spec = None\n"
    "origin = spec.origin if spec else None\n"
    "print('spec_origin', origin)\n"
    "print('spec_matches_err_path',\n"
    "      (origin == path) if (origin is not None and path is not None) else None)\n"
    "print('name_in_stdlib',\n"
    "      name in sys.stdlib_module_names if isinstance(name, str) else None)\n"
    "print('top_name', top)\n"
    "print('top_in_stdlib',\n"
    "      top in sys.stdlib_module_names if top is not None else None)\n"
    "print('not_a_package', not_a_package)\n"
    "print('path_under_sys_path0',\n"
    "      path.startswith(sys.path[0]) if path else None)\n"
    "if path:\n"
    "    try:\n"
    "        inside = os.path.commonpath([os.path.abspath(path), project_dir]) == project_dir\n"
    "    except ValueError:\n"
    "        inside = False\n"
    "else:\n"
    "    inside = None\n"
    "print('path_in_project', inside)\n"
    "print('shadow_flag',\n"
    "      bool(name in sys.stdlib_module_names and inside)\n"
    "      if isinstance(name, str) else False)\n"
    "print('package_shadow_flag', bool(not_a_package and top is not None\n"
    "      and top in sys.stdlib_module_names))\n"
)
ATTR_PROBE = (
    "try:\n"
    "    import a\n"
    "except AttributeError as err:\n"
    "    print('class', type(err).__name__)\n"
    "    print('name', getattr(err, 'name', None))\n"
    "    print('obj_type', type(getattr(err, 'obj', None)).__name__)\n"
    "    print('has_path', hasattr(err, 'path'))\n"
)

SCENARIOS = {
    "cycle": {
        "files": {"a.py": CYCLE_A, "b.py": CYCLE_B,
                  "probe.py": IMPORT_PROBE.format(stmt="import a")},
    },
    "shadow_random": {
        "files": {"random.py": "import secrets\n",
                  "probe.py": IMPORT_PROBE.format(stmt="import secrets")},
    },
    "shadow_email": {
        "files": {"email.py": "import http.client\n",
                  "probe.py": IMPORT_PROBE.format(stmt="from email.parser import Parser")},
    },
    "missing_name": {
        "files": {"a.py": "X = 1\n",
                  "probe.py": IMPORT_PROBE.format(stmt="from a import Nope")},
    },
    "missing_name_stdlib": {
        "files": {"probe.py": IMPORT_PROBE.format(stmt="from random import Nope")},
    },
    "missing_module": {
        "files": {"probe.py": IMPORT_PROBE.format(stmt="import nope")},
    },
    "attr_cycle": {
        "files": {"a.py": ATTR_A, "b.py": ATTR_B, "probe.py": ATTR_PROBE},
    },
}
BOOL_FIELDS = ("name_in_stdlib", "top_in_stdlib", "not_a_package", "path_in_project",
               "shadow_flag", "package_shadow_flag", "spec_matches_err_path")


def parse_bool(value: str | None) -> bool | None:
    return {"True": True, "False": False}.get(value) if value is not None else None


def main() -> None:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    record: dict = {"meta": {"runs_each": RUNS, "python": sys.version.split()[0]},
                    "scenarios": {}}
    for name, spec in SCENARIOS.items():
        rows = []
        with tempfile.TemporaryDirectory(prefix=f"ic99-attrs-{name}-") as tmp:
            folder = pathlib.Path(tmp)
            for rel, content in spec["files"].items():
                (folder / rel).write_text(content, encoding="utf-8")
            for _ in range(RUNS):
                done = subprocess.run([sys.executable, "probe.py"], cwd=folder,
                                      capture_output=True, text=True, timeout=60, env=env)
                rows.append({"returncode": done.returncode, "stdout": done.stdout.strip(),
                             "stderr_last": (done.stderr.strip().splitlines() or [""])[-1]})
        keys = [json.dumps(row, sort_keys=True) for row in rows]
        first = rows[0]
        fields: dict[str, str] = {}
        for line in first["stdout"].splitlines():
            if " " in line:
                key, value = line.split(" ", 1)
                fields[key] = value
        row = {
            "returncode": first["returncode"],
            "lines": first["stdout"].splitlines(),
            "fields": fields,
            "identical_runs": keys.count(keys[0]),
            "path_in_sys_path0": fields.get("path_under_sys_path0"),
        }
        for field in BOOL_FIELDS:
            row[field] = parse_bool(fields.get(field))
        record["scenarios"][name] = row
        print(f"{name:20} rc={first['returncode']} identical={keys.count(keys[0])}/5 "
              f"name={fields.get('name')} stdlib={row['name_in_stdlib']} "
              f"top={row['top_in_stdlib']} not_pkg={row['not_a_package']} "
              f"in_project={row['path_in_project']} shadow={row['shadow_flag']} "
              f"package_shadow={row['package_shadow_flag']} "
              f"spec_match={row['spec_matches_err_path']}")
    scenarios = record["scenarios"]
    with_path = [row for row in scenarios.values() if row["fields"].get("path") not in (None, "None")]
    record["summary"] = {
        "scenarios": len(scenarios),
        "with_path": len(with_path),
        "spec_matches_err_path": sum(1 for row in with_path if row["spec_matches_err_path"]),
        "name_in_stdlib": sum(1 for row in scenarios.values() if row["name_in_stdlib"]),
        "top_in_stdlib": sum(1 for row in scenarios.values() if row["top_in_stdlib"]),
        "not_a_package": sum(1 for row in scenarios.values() if row["not_a_package"]),
        "path_in_project": sum(1 for row in scenarios.values() if row["path_in_project"]),
        "shadow_flag": sum(1 for row in scenarios.values() if row["shadow_flag"]),
        "package_shadow_flag": sum(1 for row in scenarios.values()
                                   if row["package_shadow_flag"]),
        "all_identical": sum(1 for row in scenarios.values() if row["identical_runs"] == RUNS),
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("summary:", json.dumps(record["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
