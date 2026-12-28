"""A live re-run of a few recorded cells on the Linux host that runs the tests.

The recorded ceilings come from one host (4 CPUs, numpy 2.5.4 with its OpenBLAS wheel). Here
the assertions are the rule that decides each cell rather than the host's own number: the
largest whole MiB that succeeds sits one whole MiB below the limit minus the process
footprint, and the first MiB above it raises the recorded class from the recorded module.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("probe02", ROOT / "probes" / "02_ceiling.py")
probe02 = importlib.util.module_from_spec(_spec)
sys.modules["probe02"] = probe02
_spec.loader.exec_module(probe02)

_bd_spec = importlib.util.spec_from_file_location("probe04", ROOT / "probes" / "04_boundary.py")
probe04 = importlib.util.module_from_spec(_bd_spec)
sys.modules["probe04"] = probe04
_bd_spec.loader.exec_module(probe04)

CEILING = json.loads((ROOT / "results" / "02_ceiling.json").read_text(encoding="utf-8"))["cells"]
BOUNDARY = json.loads((ROOT / "results" / "04_boundary.json").read_text(encoding="utf-8"))["cells"]
BY_NAME = {name: fn for name, fn in probe04.CELLS}
ONE_THREAD = {"OPENBLAS_NUM_THREADS": "1"}


def test_ceiling_follows_the_limit_live():
    for alloc, profile, limit, metric, key, env in (
            ("bytearray", "data", 512, "vmdata", "data_512.bytearray", None),
            ("numpy_zeros", "data", 512, "vmdata", "data_512.numpy_zeros", ONE_THREAD),
            ("mmap_private", "as", 512, "vmsize", "as_512.mmap_private", None)):
        row = probe02.search(alloc, profile, limit, metric, env=env)
        recorded = CEILING[key]
        assert row["at_ceiling"].get("ok") is True, key
        assert row["first_failure"].get("ok") is False, key
        assert row["first_failure"]["class"] == recorded["first_failure_class"], key
        assert row["first_failure"]["module"] == recorded["first_failure_module"], key
        base = row["baseline"]["after_import"] or row["baseline"]["before"]
        used = base.get(metric, 0)
        assert limit - used - 2 <= row["ceiling_mib"] <= limit - used, (key, used,
                                                                      row["ceiling_mib"])


def test_boundary_cells_live():
    for name in ("data_512_mmap_private_512m", "data_512_mmap_shared_512m",
                 "rss_64m_bytearray_512m_touched", "host_float32_1gib_ones"):
        result = probe04.run_isolated(lambda fn=BY_NAME[name]: probe04._attempt(fn))
        row = result.get("result", result)
        recorded = BOUNDARY[name]
        assert row["outcome"] == recorded["outcome"], name
        for field in ("message", "errno"):
            if recorded.get(field) is not None:
                assert row.get(field) == recorded[field], (name, field)
        for field in ("moment_vmrss_mib", "moment_vmdata_mib"):
            if recorded.get(field) is not None and row.get(field) is not None:
                assert abs(row[field] - recorded[field]) <= 64, (name, field)
