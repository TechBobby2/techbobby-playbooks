"""Host facts for the environment note: Python, the Task class, GC thresholds, CPUs."""
from __future__ import annotations

import asyncio
import gc
import json
import os
import pathlib
import platform

HERE = pathlib.Path(__file__).resolve().parent


def main() -> None:
    loop_holder = {}

    async def capture():
        loop = asyncio.get_running_loop()
        loop_holder["loop"] = f"{type(loop).__module__}.{type(loop).__name__}"
        loop_holder["debug_default"] = loop.get_debug()
        return asyncio.Task

    task_class = asyncio.run(capture())
    record = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "task_class": f"{task_class.__module__}.{task_class.__name__}",
        "future_class": f"{asyncio.Future.__module__}.{asyncio.Future.__name__}",
        "py_task_class": (f"{asyncio.tasks._PyTask.__module__}."
                          f"{asyncio.tasks._PyTask.__name__}"),
        "loop_class": loop_holder["loop"],
        "debug_default": loop_holder["debug_default"],
        "gc_thresholds": list(gc.get_threshold()),
        "gc_count": list(gc.get_count()),
        "cpus": os.cpu_count(),
        "asyncio_file": asyncio.__file__,
    }
    out = HERE.parent / "results" / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
