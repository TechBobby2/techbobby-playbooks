"""Exercise cancelscope.py: constants, from_text, kind_of, read_state, from_task, gate, explain and the CLI.

    python3 probes/07_module.py    # writes results/07_module.json

The twelve explain() rows come from sandbox/measured_states.py, which reads every state out of
results/02_cells.json (the same file Table 5 to Table 7 print), so the module is never checked
against a state typed by hand.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys

from common import ROOT, save

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import cancelscope  # noqa: E402
import measured_states  # noqa: E402

CELLS = json.loads((ROOT / "results" / "02_cells.json").read_text(encoding="utf-8"))["cells"]
CANCELLED = "asyncio.exceptions.CancelledError"


def line_of(exc: BaseException) -> str:
    kind = cancelscope.kind_of(exc)
    if kind == "CANCELLED":
        return CANCELLED + (": " + str(exc) if str(exc) else "")
    if kind == "TIMEOUT":
        return "TimeoutError" + (": " + str(exc) if str(exc) else "")
    return str(exc)


def roundtrip_lines() -> list[str]:
    lines = [CANCELLED]
    for name in ("gather_child_cancelled", "cancel_with_message"):
        if CELLS[name].get("msg"):
            lines.append(CANCELLED + ": " + CELLS[name]["msg"])
    lines.append(CELLS["taskgroup_one_fails"]["msg"])
    lines.append(CELLS["destroyed_pending"]["message"])
    lines.append("TimeoutError")
    return lines


def cli(args: list[str]) -> dict:
    done = subprocess.run([sys.executable, "cancelscope.py", *args], cwd=SANDBOX,
                          capture_output=True, text=True, timeout=30)
    return {"args": args, "stdout": done.stdout.strip(), "stderr": done.stderr.strip(),
            "returncode": done.returncode}


async def from_task_scenarios() -> dict:
    """Real tasks read through from_task(): cancelled, swallowed, uncancel, re-raise, returned."""
    out: dict[str, dict] = {}
    gate = cancelscope.gate
    cancelled_error = asyncio.CancelledError

    async def sleeper():
        await asyncio.sleep(10)

    task = asyncio.create_task(sleeper())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except cancelled_error:
        pass
    out["cancelled"] = cancelscope.from_task(task)
    out["cancelled"]["gate"] = gate(cancelled_error(), out["cancelled"])

    async def swallower():
        try:
            await asyncio.sleep(10)
        except cancelled_error:
            return "swallowed"

    task = asyncio.create_task(swallower())
    await asyncio.sleep(0.01)
    task.cancel()
    out["swallowed_value"] = await task
    out["swallowed"] = cancelscope.from_task(task)
    out["swallowed"]["gate"] = gate(cancelled_error(), out["swallowed"])

    async def uncanceller():
        try:
            await asyncio.sleep(10)
        except cancelled_error:
            asyncio.current_task().uncancel()
            return "uncancelled"

    task = asyncio.create_task(uncanceller())
    await asyncio.sleep(0.01)
    task.cancel()
    out["uncancelled_value"] = await task
    out["uncancelled"] = cancelscope.from_task(task)
    out["uncancelled"]["gate"] = gate(cancelled_error(), out["uncancelled"])

    async def reraiser():
        try:
            await asyncio.sleep(10)
        except cancelled_error:
            raise

    task = asyncio.create_task(reraiser())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except cancelled_error:
        pass
    out["reraised"] = cancelscope.from_task(task, reraised=True)
    out["reraised"]["gate"] = gate(cancelled_error(), out["reraised"])

    async def quick():
        return "done"

    task = asyncio.create_task(quick())
    out["returned_value"] = await task
    out["returned"] = cancelscope.from_task(task)
    out["returned"]["gate"] = gate(cancelled_error(), out["returned"])

    task = asyncio.create_task(sleeper())
    await asyncio.sleep(0.01)
    try:
        cancelscope.from_task(task)
        out["pending_error"] = ""
    except ValueError as bad:
        out["pending_error"] = str(bad)
    task.cancel()
    try:
        await task
    except cancelled_error:
        pass

    future = asyncio.get_running_loop().create_future()
    future.cancel()
    out["future"] = cancelscope.from_task(future)
    out["future"]["gate"] = gate(cancelled_error(), out["future"])

    task = asyncio.create_task(sleeper())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except cancelled_error:
        pass
    out["shield"] = cancelscope.from_task(task, scope="shield")
    out["shield"]["gate"] = gate(cancelled_error(), out["shield"])
    return out


def main() -> None:
    constants = {
        "kinds": len(cancelscope.KINDS),
        "scopes": len(cancelscope.SCOPES),
        "gates": len(cancelscope.GATES),
        "samples": len(cancelscope.SAMPLES),
    }
    example = cancelscope.from_text("asyncio.exceptions.CancelledError: draining")
    from_text = {"kind": cancelscope.kind_of(example), "message": str(example),
                 "arg_count": len(example.args), "class": type(example).__name__}
    from_text_log = []
    for line in ("  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)",
                 "ERROR:asyncio:Task was destroyed but it is pending!"):
        exc = cancelscope.from_text(line)
        from_text_log.append({"line": line, "kind": cancelscope.kind_of(exc),
                              "message": str(exc), "gate": cancelscope.gate(exc)})
    try:
        cancelscope.from_text("hello")
    except ValueError as bad:
        bad_text_error = str(bad)
    else:
        bad_text_error = ""
    measured = measured_states.entries(CELLS)
    explains: dict[str, dict] = {}
    explain_states: dict[str, dict] = {}
    explain_cells: dict[str, str] = {}
    for name, entry in measured.items():
        explain_states[name] = entry["state"]
        explain_cells[name] = entry["cell"]
        explains[name] = cancelscope.explain(cancelscope.from_text(entry["text"]), entry["state"])
    roundtrip = []
    for line in roundtrip_lines():
        exc = cancelscope.from_text(line)
        roundtrip.append({"line": line, "kind": cancelscope.kind_of(exc),
                          "message": str(exc), "round_trip": line_of(exc) == line})
    clis = {
        "plain": cli([]),
        "swallowed": cli(["--text", CANCELLED, "--cancelled", "no", "--cancelling", "1",
                          "--returned"]),
        "shield": cli(["--text", CANCELLED, "--scope", "shield", "--cancelled", "yes",
                       "--cancelling", "1"]),
        "timeout": cli(["--text", "TimeoutError"]),
        "group": cli(["--text", CELLS["taskgroup_one_fails"]["msg"]]),
        "pending": cli(["--text", CELLS["destroyed_pending"]["message"]]),
        "json": cli(["--json", "--text", "asyncio.exceptions.CancelledError: draining",
                     "--cancelled", "no", "--cancelling", "1", "--returned"]),
        "reraised": cli(["--text", CANCELLED, "--cancelled", "yes", "--cancelling", "1",
                         "--reraised"]),
        "bad": cli(["--text", "hello"]),
    }
    from_task = asyncio.run(from_task_scenarios())
    payload = {"constants": constants, "from_text": from_text, "bad_text_error": bad_text_error,
               "from_text_log": from_text_log,
               "explain_cells": explain_cells, "explain_states": explain_states,
               "explains": explains, "roundtrip": roundtrip, "cli": clis,
               "from_task": from_task}
    save("07_module.json", payload)
    print("constants", constants)
    print("from_text", from_text, "| bad:", bad_text_error[:60])
    for name, record in explains.items():
        print(f"  {name:28s} cell={explain_cells[name]:26s} kind={record['kind']:16s} "
              f"gate={record['gate']}")
    for name, record in from_task.items():
        if isinstance(record, dict):
            print(f"from_task {name:12s} cancelled={record['cancelled']} "
                  f"cancelling={record['cancelling']} returned={record['returned']} "
                  f"gate={record.get('gate', '')}")
        else:
            print(f"from_task {name:12s} {record!r}")
    for name, record in clis.items():
        print(f"cli {name:10s} rc={record['returncode']} {record['stdout'][:90]!r} "
              f"err={record['stderr'][:40]!r}")


if __name__ == "__main__":
    main()
