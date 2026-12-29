#!/usr/bin/env python3
"""What enoent.py says on every fixture, its CLI rows, and a few edge inputs."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "07_module.json"
CLI = ROOT / "sandbox" / "enoent.py"
DRIVER = ROOT / "sandbox" / "enoent_cases.py"
sys.path.insert(0, str(ROOT / "sandbox"))

import enoent  # noqa: E402
import enoent_cases  # noqa: E402

EXPECTED = {
    "missing_file": "missing-file",
    "missing_parent": "missing-parent",
    "broken_symlink": "broken-symlink",
    "tilde_path": "tilde-not-expanded",
    "trailing_newline": "trailing-whitespace",
    "nfd_filename": "unicode-normalization",
    "other_cwd": "relative-to-script",
    "argv_string": "argv-string-command",
    "missing_cwd": "missing-cwd",
    "missing_interpreter": "missing-shebang-interpreter",
    "crlf_shebang": "crlf-shebang",
    "missing_loader": "missing-elf-interpreter",
    "empty_path": "empty-path",
    "deleted_cwd": "deleted-cwd",
    "enotdir_control": "not-enoent",
}


def run_case(name: str) -> dict:
    folder = tempfile.mkdtemp(prefix=f"enoent-m-{name}-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, str(DRIVER), name], cwd=folder,
                              capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(done.stderr[-300:])
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def cli_row(args: list[str], cwd: str) -> dict:
    done = subprocess.run([sys.executable, str(CLI), *args], cwd=cwd, capture_output=True,
                          text=True, timeout=60)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    first = lines[0] if lines else ""
    kind = first.split("\t", 1)[0] if first and "\t" in first else ""
    if not kind and first.startswith("{"):
        try:
            kind = json.loads(first).get("kind", "")
        except json.JSONDecodeError:
            kind = ""
    return {"args": args, "returncode": done.returncode, "stdout": done.stdout.strip(),
            "stdout_first": first, "kind": kind,
            "stderr_head": done.stderr.splitlines()[0] if done.stderr else ""}


def main() -> None:
    verdicts = {}
    for name in enoent_cases.ORDER:
        result = run_case(name)
        diag = result["diag"]
        verdicts[name] = {"expected": EXPECTED[name], "kind": diag["kind"],
                          "detail": diag["detail"], "suggestion": diag["suggestion"],
                          "correct": diag["kind"] == EXPECTED[name]}

    cli = {}
    rows = [
        ("missing_parent", ["--errno", "2", "--filename", "out/a.txt"], "plain"),
        ("broken_symlink", ["--errno", "2", "--filename", "link.txt"], "symlink"),
        ("trailing_newline", ["--errno", "2", "--filename", "data.txt\n"], "data"),
        ("subprocess_string", ["--errno", "2", "--filename", "ls -l", "--call", "subprocess"],
         "plain"),
        ("exec_shebang", ["--errno", "2", "--filename", "./s1.sh", "--call", "exec"], "script"),
        ("chdir_missing", ["--errno", "2", "--filename", "nodir", "--call", "chdir"], "plain"),
        ("enotdir", ["--errno", "20", "--filename", "data.txt/x"], "file"),
        ("json_output", ["--errno", "2", "--filename", "missing.txt", "--json"], "plain"),
        ("bad_call", ["--errno", "2", "--filename", "x", "--call", "stat"], "plain"),
        ("no_arguments", [], "plain"),
    ]
    for name, args, fixture in rows:
        folder = tempfile.mkdtemp(prefix=f"enoent-cli-{name}-")
        try:
            if fixture == "symlink":
                os.symlink("target-nope", os.path.join(folder, "link.txt"))
            elif fixture == "data":
                pathlib.Path(folder, "data.txt").write_text("payload\n", encoding="utf-8")
            elif fixture == "script":
                script = pathlib.Path(folder, "s1.sh")
                script.write_text("#!/no/such/python3\necho hi\n", encoding="utf-8")
                script.chmod(0o755)
            elif fixture == "file":
                pathlib.Path(folder, "data.txt").write_text("payload\n", encoding="utf-8")
            cli[name] = cli_row(args, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    edges = {}
    edges["enotdir"] = enoent.diagnose(20, "data.txt/x")
    edges["other_errno"] = enoent.diagnose(13, "locked/f.txt")
    edges["deleted_cwd_name"] = enoent.diagnose(2, None, call="getcwd")
    edges["trailing_tab"] = enoent.diagnose(2, "data.txt\t")
    edges["tilde_alone"] = enoent.diagnose(2, "~")
    edges["empty"] = enoent.diagnose(2, "")
    edges["nfd_but_missing"] = enoent.diagnose(2, "\ud55c\uae00.txt")
    for key, value in list(edges.items()):
        if isinstance(value, dict):
            edges[key] = {k: value[k] for k in ("kind", "detail", "suggestion")}

    summary = {
        "cases": len(verdicts),
        "correct": sum(1 for row in verdicts.values() if row["correct"]),
        "kinds_used": len({row["kind"] for row in verdicts.values()}),
        "kinds_total": len(enoent.KINDS),
        "cli_rows": len(cli),
        "cli_ok": sum(1 for row in cli.values() if row["returncode"] == 0),
        "cli_kinds": sorted({row["kind"] for row in cli.values() if row["kind"]}),
    }
    record = {"meta": {"python": platform.python_version(), **summary},
              "constants": {"kinds": len(enoent.KINDS), "calls": len(enoent.CALLS),
                            "kinds_list": list(enoent.KINDS)},
              "verdicts": verdicts, "cli_order": [row[0] for row in rows], "cli": cli,
              "edge_cases": edges, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name, row in verdicts.items():
        print(f"{name:20} expected={row['expected']:28} got={row['kind']:28} ok={row['correct']}")
    for name in record["cli_order"]:
        row = cli[name]
        print(f"CLI {name:18} rc={row['returncode']} kind={row['kind']:28} "
              f"first={row['stdout_first'][:64]!r}")


if __name__ == "__main__":
    main()
