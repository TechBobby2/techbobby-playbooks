"""pathdoctor: say why a module is or is not importable from the current sys.path.

    python pathdoctor.py app --script scripts/run.py

Only directories on sys.path are examined: a module inside a zip or zipapp archive, or
behind a PEP 660 editable install (_EditableFinder), is not seen and reports as missing or
project_root_missing.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field

STDLIB_DIR = os.path.dirname(os.__file__)


def entry_kind(entry: str, cwd: str | None = None, stdlib: str = STDLIB_DIR) -> str:
    """Name a sys.path entry by its role: cwd, stdlib, lib-dynload, site-packages or other."""
    if entry == "":
        return "cwd (empty string)"
    if entry.endswith(".zip"):
        return "stdlib zip"
    name = os.path.basename(entry.rstrip(os.sep))
    if name == "lib-dynload":
        return "lib-dynload"
    if name == "site-packages":
        return "site-packages"
    if os.path.abspath(entry) == os.path.abspath(stdlib):
        return "stdlib"
    if cwd and os.path.abspath(entry) == os.path.abspath(cwd):
        return "cwd"
    return "other"


def read_pth(path: str) -> dict:
    """Split a .pth file into path lines and executable import lines (comments skipped)."""
    entries, imports = [], []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            if line.startswith(("import ", "import\t")):
                imports.append(line)
            else:
                entries.append(line)
    return {"entries": entries, "imports": imports}


def module_file(directory: str, module: str) -> str | None:
    """What a directory supplies for a top-level module: a file, a package, or a namespace dir."""
    package = os.path.join(directory, module, "__init__.py")
    if os.path.isfile(package):
        return package
    single = os.path.join(directory, module + ".py")
    if os.path.isfile(single):
        return single
    folder = os.path.join(directory, module)
    if os.path.isdir(folder):
        return "namespace:" + folder
    return None


def locate_above(script: str, module: str, levels: int = 4) -> list[str]:
    """Directories at or above the script's folder that hold `module`, nearest first."""
    found = []
    folder = os.path.dirname(os.path.realpath(script))
    for _ in range(levels + 1):
        if module_file(folder, module):
            found.append(folder)
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return found


def scan(module: str, sys_path: list[str], cwd: str | None = None) -> list[tuple[str, str]]:
    """(sys.path entry, file) for every entry that provides `module`, in sys.path order."""
    hits = []
    for entry in sys_path:
        base = entry or cwd or os.getcwd()
        hit = module_file(base, module)
        if hit:
            hits.append((entry or base, hit))
    return hits


def launch_kind(script: str | None) -> str:
    """How this interpreter was started, as far as a script path can say."""
    if script is None:
        return "interactive"
    if script in ("-c", "-m"):
        return "dash-" + script[1]
    if script == "-":
        return "stdin"
    return "script"


@dataclass
class Report:
    module: str
    verdict: str
    hint: str
    origin: str | None = None
    copies: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    entry0: str = ""
    entry0_kind: str = ""
    launch: str = "script"
    kinds: list[str] = field(default_factory=list)


def diagnose(module: str, sys_path: list[str] | None = None, script: str | None = None,
             cwd: str | None = None, stdlib: str = STDLIB_DIR) -> Report:
    """Scan the path the target launch would use, without importing anything.

    With a script argument (a file, or -m, -c, -) entry 0 is replaced by what that launch
    mode prepends: the script's folder after resolving symlinks for a script, the empty
    string (cwd) for -m, -c and stdin. When the interpreter itself runs in safe-path mode
    (-P or PYTHONSAFEPATH) nothing is prepended, so the path is read as it stands. Hands-on
    diagnosis from the project root therefore judges app/main.py by app/ rather than by
    the root the diagnostic tool itself was started from. Run the tool with the same flag
    as the target (for example -P when the target runs with -P), so a safe-path launch is
    read as it stands instead of being simulated. Only directories are read: a module
    inside a zip or zipapp archive, or behind a PEP 660 editable install (_EditableFinder),
    is not seen and reports as missing or project_root_missing.
    """
    sys_path = list(sys.path if sys_path is None else sys_path)
    cwd = cwd or os.getcwd()
    launch = launch_kind(script)
    simulated = script is not None and not getattr(sys.flags, "safe_path", False)
    if simulated:
        if script in ("-m", "-c", "-"):
            entry0 = ""
        else:
            entry0 = os.path.dirname(os.path.realpath(script))
        sys_path = [entry0] + sys_path[1:]
    kinds = [entry_kind(entry, cwd=cwd, stdlib=stdlib) for entry in sys_path]
    if simulated and script not in ("-m", "-c", "-"):
        kinds = ["script dir"] + kinds[1:]
    hits = scan(module, sys_path, cwd=cwd)
    regular = [(entry, path) for entry, path in hits if not path.startswith("namespace:")]
    namespaces = [path.split(":", 1)[1] for _, path in hits if path.startswith("namespace:")]
    candidates = locate_above(script, module) if script else []
    report = Report(module=module, verdict="", hint="", entry0=sys_path[0] if sys_path else "",
                    entry0_kind=kinds[0] if kinds else "", launch=launch,
                    candidates=candidates, kinds=kinds)
    if module in sys.builtin_module_names:
        report.verdict, report.origin = "importable", "<builtin>"
        report.hint = f"{module} is built into the interpreter."
    elif regular:
        report.origin = regular[0][1]
        report.copies = [path for _, path in regular[1:]]
        if report.copies:
            report.verdict = "shadowed"
            report.hint = (f"import {module} loads {report.origin}; other copies sit at "
                           + ", ".join(report.copies) + ".")
        else:
            report.verdict = "importable"
            report.hint = f"import {module} resolves to {report.origin}."
    elif namespaces:
        report.origin = "namespace:" + namespaces[0]
        report.verdict = "namespace_only"
        report.hint = (f"{module} is a namespace package with no __init__.py under "
                       + ", ".join(namespaces) + ": attributes defined in __init__.py are gone.")
    elif candidates:
        report.verdict = "project_root_missing"
        report.hint = (f"{module} is in {candidates[0]}, which is not on sys.path. Run "
                       f"'python -m {module}.main' from there, set PYTHONPATH={candidates[0]}, "
                       "or insert that directory at the top of the script.")
    else:
        report.verdict = "missing"
        report.hint = (f"no {module}.py or {module}/__init__.py beside or above the script. "
                       "Check the package name, the virtualenv, and the working directory.")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Explain why a module is or is not importable.")
    parser.add_argument("module", help="top-level module or package name")
    parser.add_argument("--script", help="the script being run")
    args = parser.parse_args(argv)
    report = diagnose(args.module, script=args.script)
    print(f"launch: {report.launch} ({args.script or 'no --script'})")
    print(f"sys.path[0]: {report.entry0_kind} -> {report.entry0!r}")
    print(f"module {report.module}: " + (f"found at {report.origin}" if report.origin
                                         else "not importable"))
    print("sys.path kinds: " + ", ".join(report.kinds))
    if report.candidates:
        print("beside/above the script: " + ", ".join(report.candidates))
    if report.copies:
        print("other copies on sys.path: " + ", ".join(report.copies))
    print(f"verdict: {report.verdict}")
    print(f"hint: {report.hint}")
    return 0 if report.verdict == "importable" else 1


if __name__ == "__main__":
    sys.exit(main())
