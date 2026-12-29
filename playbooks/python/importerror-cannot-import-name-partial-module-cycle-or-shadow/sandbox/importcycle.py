#!/usr/bin/env python3
"""importcycle: read an ImportError or AttributeError line, classify it, and find import cycles.

Standard library only. It does not import the project it reads. Given a folder of Python
files it parses top-level imports with ast and reports a cycle in the import graph; given
an error line it names the exception, the module, the attribute and whether the module was
still initializing when the name was looked up.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

KINDS = ("circular-import", "missing-name", "missing-module", "missing-attribute")

_IMPORT = re.compile(
    r"(?:[\w.]+\.)?ImportError: cannot import name '([^']+)' from "
    r"(?:(partially initialized) module )?'([^']+)'"
    r"(?: \(most likely due to a circular import\))?"
    r"(?: \((.+)\))?\s*$"
)
_MODULE = re.compile(
    r"(?:[\w.]+\.)?ModuleNotFoundError: No module named '([^']+)'"
    r"(?:; '[^']+' is not a package)?\s*$"
)
_ATTR_PARTIAL = re.compile(
    r"(?:[\w.]+\.)?AttributeError: partially initialized module '([^']+)' "
    r"has no attribute '([^']+)' \(most likely due to a circular import\)\s*$"
)
_ATTR_SUBMODULE = re.compile(
    r"(?:[\w.]+\.)?AttributeError: cannot access submodule '([^']+)' "
    r"of module '([^']+)' \(most likely due to a circular import\)\s*$"
)
_ATTR_PLAIN = re.compile(
    r"(?:[\w.]+\.)?AttributeError: module '([^']+)' has no attribute '([^']+)'\s*$"
)

SAMPLES = (
    "ImportError: cannot import name 'A' from partially initialized module 'a' "
    "(most likely due to a circular import) (/app/a.py)",
    "AttributeError: partially initialized module 'a' has no attribute 'A' "
    "(most likely due to a circular import)",
    "ImportError: cannot import name 'SystemRandom' from 'random' (/app/random.py)",
    "ModuleNotFoundError: No module named 'nope'",
)

ACTIONS = {
    "circular-import": (
        "move the import inside the function that calls it, or below the definition it "
        "needs, or move the shared name to a third module both sides import"
    ),
    "missing-name": (
        "the module loaded but does not define that name: check the spelling, the __all__, "
        "or a local file shadowing the standard library module it came from"
    ),
    "missing-module": (
        "no module of that name was found: check the spelling, sys.path and the working "
        "directory, install the distribution that provides it, or rename a local .py file "
        "that shadows the package (the is-not-a-package suffix names it)"
    ),
    "missing-attribute": (
        "the module loaded fully and has no such attribute: check the name, the version, "
        "or whether the file that owns the name is the one you think it is"
    ),
}


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def parse_error(text: str) -> dict:
    """Parse one error line into its parts. Raises ValueError when it is not an import error.

    A line that matches two different shapes is ambiguous and raises ValueError as well.
    """
    line = _last_line(text)
    hits: list[dict] = []
    match = _IMPORT.search(line)
    if match:
        name, partial, module, path = match.groups()
        hits.append({
            "kind": "circular-import" if partial else "missing-name",
            "exc": "ImportError", "name": name, "module": module,
            "partial": bool(partial), "path": path,
        })
    match = _MODULE.search(line)
    if match:
        hits.append({"kind": "missing-module", "exc": "ModuleNotFoundError",
                     "name": None, "module": match.group(1), "partial": False,
                     "path": None})
    match = _ATTR_PARTIAL.search(line)
    if match:
        hits.append({"kind": "circular-import", "exc": "AttributeError",
                     "name": match.group(2), "module": match.group(1),
                     "partial": True, "path": None})
    match = _ATTR_SUBMODULE.search(line)
    if match:
        hits.append({"kind": "circular-import", "exc": "AttributeError",
                     "name": match.group(1), "module": match.group(2),
                     "partial": True, "path": None})
    match = _ATTR_PLAIN.search(line)
    if match:
        hits.append({"kind": "missing-attribute", "exc": "AttributeError",
                     "name": match.group(2), "module": match.group(1),
                     "partial": False, "path": None})
    if not hits:
        raise ValueError("not an import error line")
    if len(hits) > 1:
        raise ValueError("ambiguous: multiple import error shapes matched")
    return hits[0]


def classify(text: str) -> str:
    """Return one of KINDS, or 'unknown' when the text is not an import error line."""
    try:
        return parse_error(text)["kind"]
    except ValueError as exc:
        if str(exc).startswith("ambiguous"):
            raise
        return "unknown"


def _is_type_checking(test: ast.AST) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _is_main_guard(test: ast.AST) -> bool:
    return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "__name__")


def _walk_top(stmts: list[ast.stmt]):
    """Yield module-level import nodes that run at import time, skipping defs and guards.

    A class body runs while the module loads, so the imports directly in it are included;
    method bodies are not. The body of `if TYPE_CHECKING:` is skipped, but its `else:`
    branch runs at runtime and is kept.
    """
    for node in stmts:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node
        elif isinstance(node, ast.ClassDef):
            yield from _walk_top(node.body)
        elif isinstance(node, ast.If):
            if _is_main_guard(node.test):
                continue
            if _is_type_checking(node.test):
                yield from _walk_top(node.orelse)
                continue
            yield from _walk_top(node.body)
            yield from _walk_top(node.orelse)
        elif isinstance(node, ast.Try):
            yield from _walk_top(node.body)
            for handler in node.handlers:
                yield from _walk_top(handler.body)
            yield from _walk_top(node.orelse)
            yield from _walk_top(node.finalbody)
        elif isinstance(node, ast.With):
            yield from _walk_top(node.body)


def top_level_imports(source: str, module: str = "", is_package: bool = False) -> list[dict]:
    """Return the imports a module runs when it is imported.

    Imports inside functions and the body of `if TYPE_CHECKING:` are not included. Imports
    in a class body are included (a class body runs while the module loads), and so is the
    `else:` branch of a TYPE_CHECKING guard (it runs at runtime). `if __name__ ==
    '__main__':` blocks are skipped. Relative imports resolve against `module` (the dotted
    module name of the file) and `is_package` (True for __init__.py).
    """
    tree = ast.parse(source)
    found: list[dict] = []
    for node in _walk_top(tree.body):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append({"module": alias.name, "names": [], "form": "import",
                              "lineno": node.lineno})
            continue
        if node.level == 0:
            target = node.module or ""
        else:
            anchor = module if is_package else module.rpartition(".")[0]
            parts = anchor.split(".") if anchor else []
            drop = node.level - 1
            base = ".".join(parts[:len(parts) - drop]) if drop else anchor
            target = base + ("." + node.module if node.module else "")
        names = [alias.name for alias in node.names]
        found.append({"module": target, "names": names, "form": "from",
                      "lineno": node.lineno})
    return found


def module_name(rel_path: str) -> tuple[str, bool]:
    """'pkg/sub.py' -> ('pkg.sub', False); 'pkg/__init__.py' -> ('pkg', True)."""
    path = Path(rel_path)
    parts = list(path.with_suffix("").parts)
    is_package = bool(parts) and parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return ".".join(parts), is_package


def build_graph(files: dict[str, str]) -> dict[str, list[str]]:
    """Map each local module to the local modules its top-level imports load first."""
    modules: dict[str, tuple[str, bool]] = {}
    for rel_path in files:
        if not rel_path.endswith(".py"):
            continue
        name, is_package = module_name(rel_path)
        modules[name] = (files[rel_path], is_package)
    graph: dict[str, list[str]] = {}
    for name, (source, is_package) in sorted(modules.items()):
        edges: set[str] = set()

        def add_local(target: str) -> None:
            """A dotted import loads the parent package first, so record every local part."""
            if not target:
                return
            parts = target.split(".")
            for size in range(1, len(parts) + 1):
                candidate = ".".join(parts[:size])
                if candidate in modules and candidate != name:
                    edges.add(candidate)

        for item in top_level_imports(source, name, is_package):
            target = item["module"]
            add_local(target)
            if item["form"] == "from":
                for attr in item["names"]:
                    candidate = f"{target}.{attr}" if target else attr
                    add_local(candidate)
        graph[name] = sorted(edges)
    return graph


def find_cycle(graph: dict[str, list[str]]) -> list[str]:
    """Return one cycle as a closed path ['a', 'b', 'a'], or [] when the graph is acyclic."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for nxt in sorted(graph.get(node, [])):
            if state.get(nxt) == 0 or nxt not in state:
                found = visit(nxt)
                if found:
                    return found
            elif state.get(nxt) == 1:
                start = stack.index(nxt)
                return stack[start:] + [nxt]
        stack.pop()
        state[node] = 2
        return []

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return []


def explain(text: str, graph: dict[str, list[str]] | None = None) -> dict:
    """Parse the line and add the cycle (if a graph is given) and one suggested action."""
    parsed = parse_error(text)
    out = dict(parsed)
    out["cycle"] = find_cycle(graph) if graph is not None else []
    out["action"] = ACTIONS[parsed["kind"]]
    return out


def scan(folder: str) -> dict[str, list[str]]:
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"not a directory: {folder}")
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        files[rel] = path.read_text(encoding="utf-8", errors="replace")
    return build_graph(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="importcycle.py",
                                     description="Classify an import error and find a cycle.")
    parser.add_argument("--text", help="the error line (or a whole traceback)")
    parser.add_argument("--graph", help="a folder of Python files to scan for top-level cycles")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)

    if args.text is None and args.graph is None:
        for sample in SAMPLES:
            parsed = parse_error(sample)
            print(f"{parsed['kind']}\t{parsed['module']}\t{parsed['name'] or '-'}")
        return 0

    graph = None
    if args.graph is not None:
        try:
            graph = scan(args.graph)
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.text is not None:
        try:
            result = explain(args.text, graph)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(f"{result['kind']}: {result['exc']} name={result['name']} "
                  f"module={result['module']} partial={result['partial']}")
            if result["cycle"]:
                print("cycle: " + " -> ".join(result["cycle"]))
            print("action: " + result["action"])
        return 0

    cycle = find_cycle(graph or {})
    if args.json:
        print(json.dumps({"graph": graph, "cycle": cycle}, ensure_ascii=False, sort_keys=True))
    else:
        print("cycle: " + " -> ".join(cycle) if cycle else "no cycle")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
