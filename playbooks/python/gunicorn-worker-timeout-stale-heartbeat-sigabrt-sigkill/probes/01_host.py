"""The host, the package versions and the gunicorn defaults every measurement starts from."""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import platform
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gprobe  # noqa: E402

OUT = gprobe.RESULTS / "01_host.json"


def mem_total_kb() -> int:
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            return int(line.split()[1])
    return 0


def main() -> None:
    import gunicorn
    import uvicorn
    from gunicorn.config import Config

    config = Config()
    wall = time.time()
    monotonic = time.monotonic()
    record = {
        "written": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "cpus": os.cpu_count(),
        "mem_total_kb": mem_total_kb(),
        "gunicorn": gunicorn.__version__,
        "uvicorn": uvicorn.__version__,
        "gunicorn_source": str(pathlib.Path(gunicorn.__file__).resolve().parent),
        "uvicorn_source": str(pathlib.Path(uvicorn.__file__).resolve().parent),
        "loopback": "127.0.0.1",
        "defaults": {
            "timeout": config.timeout,
            "graceful_timeout": config.graceful_timeout,
            "keepalive": config.keepalive,
            "workers": config.workers,
            "preload_app": config.preload_app,
            "worker_tmp_dir": str(config.worker_tmp_dir),
            "max_requests": config.max_requests,
            "backlog": config.backlog,
            "worker_class": str(config.worker_class_str),
        },
        "clocks": {
            "wall_epoch_s": int(wall),
            "monotonic_s": round(monotonic, 3),
            "wall_minus_monotonic_s": int(wall - monotonic),
        },
    }
    gprobe.write_result("01_host.json", record)
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
