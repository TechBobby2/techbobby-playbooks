"""threadlimit.py: limits parser, status parser, per-UID count, budget, exception classifier."""
from __future__ import annotations

import errno
import pathlib

import threadlimit

LIMITS_TEXT = """\
Limit                     Soft Limit           Hard Limit           Units
Max cpu time              300                  300                  seconds
Max file size             536870912            536870912            bytes
Max data size             2147483648           2147483648           bytes
Max stack size            8388608              unlimited            bytes
Max core file size        0                    unlimited            bytes
Max resident set          unlimited            unlimited            bytes
Max processes             256                  256                  processes
Max open files            1024                 4096                 files
Max locked memory         8388608              8388608              bytes
Max address space         unlimited            unlimited            bytes
Max file locks            unlimited            unlimited            locks
Max pending signals       15691                15691                signals
Max msgqueue size         819200               819200               bytes
Max nice priority         0                    0
Max realtime priority     0                    0
Max realtime timeout      unlimited            unlimited            us
"""

STATUS_TEXT = """\
Name:\tpython3
State:\tR (running)
Tgid:\t4
Uid:\t1000\t1000\t1000\t1000
VmPeak:\t   14940 kB
VmSize:\t   14932 kB
VmRSS:\t    9396 kB
Threads:\t1
"""


def test_parse_limits_reads_the_five_keys():
    limits = threadlimit.parse_limits(LIMITS_TEXT)
    assert set(limits) == {"nproc", "as", "stack", "nofile", "data"}
    assert limits["nproc"].soft == 256 and limits["nproc"].hard == 256
    assert limits["nproc"].unit == "processes"
    assert limits["as"].soft is None and limits["as"].unlimited is True
    assert limits["stack"].soft == 8388608 and limits["stack"].hard is None
    assert limits["nofile"].soft == 1024 and limits["nofile"].hard == 4096
    assert limits["data"].soft == 2147483648


def test_parse_status_picks_threads_and_vmsize():
    status = threadlimit.parse_status(STATUS_TEXT)
    assert status == {"vmpeak_kb": 14940, "vmsize_kb": 14932, "vmrss_kb": 9396, "threads": 1}


def test_threads_owned_counts_only_the_uid(tmp_path: pathlib.Path):
    for pid, uid, threads in (("1", "1000", 2), ("2", "1000", 5), ("3", "0", 9)):
        proc = tmp_path / pid
        proc.mkdir()
        (proc / "status").write_text(
            f"Name:\tt\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\nThreads:\t{threads}\n")
    assert threadlimit.threads_owned(uid=1000, proc_root=str(tmp_path)) == 7
    assert threadlimit.threads_owned(uid=0, proc_root=str(tmp_path)) == 9
    assert threadlimit.threads_owned(uid=4242, proc_root=str(tmp_path)) == 0
    assert threadlimit.threads_owned(uid=1000, proc_root=str(tmp_path / "missing")) == 0


def test_thread_cost_is_stack_plus_20k_and_arena():
    assert threadlimit.thread_cost_bytes(8 * 1024 * 1024) == 8212 * 1024
    assert threadlimit.thread_cost_bytes(1024 * 1024) == 1044 * 1024
    assert threadlimit.thread_cost_bytes(65536) == 84 * 1024
    assert threadlimit.thread_cost_bytes(0) == 20 * 1024
    assert threadlimit.thread_cost_bytes(8 * 1024 * 1024, arena=True) == 73748 * 1024


def test_unlimited_stack_uses_the_documented_default():
    # pthread_create(3): with RLIMIT_STACK unlimited, a per-architecture value is used,
    # 2 MB on most architectures and 4 MB on POWER and Sparc-64.
    assert threadlimit.thread_cost_bytes(None) == 2068 * 1024
    assert threadlimit.thread_cost_bytes(None, machine="x86_64") == 2068 * 1024
    assert threadlimit.thread_cost_bytes(None, machine="ppc64le") == 4116 * 1024
    assert threadlimit.thread_cost_bytes(None, machine="sparc64") == 4116 * 1024
    assert threadlimit.thread_cost_bytes(None, arena=True) == (2068 + 65536) * 1024


def test_plan_takes_its_stack_default_from_the_snapshot():
    def snap(stack_soft):
        return {"limits": {"nproc": threadlimit.Limit(256, 256, "processes"),
                           "as": threadlimit.Limit(128 * 1024 * 1024, None, "bytes"),
                           "stack": threadlimit.Limit(stack_soft, None, "bytes")},
                "status": {"vmsize_kb": 17_308}, "owned": 3, "threads_max": None}

    one_mb = threadlimit.plan(snap(1024 * 1024))
    assert one_mb["per_thread_bytes"] == 1044 * 1024
    assert one_mb["as"] == 108
    unlimited = threadlimit.plan(snap(None))
    assert unlimited["per_thread_bytes"] == 2068 * 1024
    assert unlimited["as"] == (128 * 1024 - 17_308) // 2068
    # An explicit stack argument still wins over the snapshot.
    explicit = threadlimit.plan(snap(8 * 1024 * 1024), stack_bytes=1024 * 1024)
    assert explicit["per_thread_bytes"] == 1044 * 1024


def test_plan_says_its_stack_bytes_is_an_override():
    """plan()'s None takes the snapshot's RLIMIT_STACK; thread_cost_bytes(None) is unlimited."""
    doc = threadlimit.plan.__doc__ or ""
    assert "use the RLIMIT_STACK soft" in doc and "snapshot read" in doc
    assert "unlimited" in doc and "thread_cost_bytes" in doc


def test_example_plan_label_names_the_stack_it_prices():
    import os
    import resource
    import subprocess
    import sys

    root = pathlib.Path(__file__).resolve().parent.parent
    script = root / "probes" / "example_plan.py"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "sandbox")

    def label_with(soft_limit):
        code = ("import resource, runpy, sys\n"
                f"resource.setrlimit(resource.RLIMIT_STACK, ({soft_limit!r}, "
                "resource.RLIM_INFINITY))\n"
                f"sys.argv = [{str(script)!r}]\n"
                f"runpy.run_path({str(script)!r}, run_name='__main__')\n")
        done = subprocess.run([sys.executable, "-c", code], env=env,
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-300:]
        return [line for line in done.stdout.splitlines() if line.startswith("per thread,")][0]

    unlimited_cost = threadlimit.thread_cost_bytes(None) // 1024
    assert label_with(resource.RLIM_INFINITY) == (
        f"per thread, unlimited stack, no arena: {unlimited_cost} KiB")
    one_mb_cost = threadlimit.thread_cost_bytes(1024 * 1024) // 1024
    assert label_with(1024 * 1024) == (
        f"per thread, 1 MB stack, no arena: {one_mb_cost} KiB")


def test_budget_names_nproc_as_the_binding_limit():
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=None, vmsize_bytes=17_000_000)
    assert out["nproc"] == 253
    assert out["as"] is None
    assert out["binding"] == "nproc"
    assert out["headroom"] == 253
    # lowering the stack cannot get past the per-UID limit
    out = threadlimit.budget(nproc=32, owned=3, as_bytes=128 * 1024 * 1024,
                            vmsize_bytes=17_000_000, stack_bytes=65536)
    assert out["nproc"] == 29
    assert out["as"] > 29
    assert out["binding"] == "nproc"


def test_budget_names_address_space_when_it_is_smaller():
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=128 * 1024 * 1024,
                            vmsize_bytes=17_308 * 1024, stack_bytes=8 * 1024 * 1024)
    assert out["as"] == 13
    assert out["binding"] == "as"
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=128 * 1024 * 1024,
                            vmsize_bytes=17_308 * 1024, stack_bytes=1024 * 1024)
    assert out["as"] == 108
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=128 * 1024 * 1024,
                            vmsize_bytes=17_000_000, stack_bytes=1024 * 1024)
    assert out["as"] == 109


def test_budget_with_arena_counts_64_mib_per_thread():
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=128 * 1024 * 1024,
                            vmsize_bytes=17_000_000, stack_bytes=8 * 1024 * 1024,
                            arena=True)
    assert out["as"] == 1
    assert out["binding"] == "as"


def test_budget_with_kernel_thread_table():
    out = threadlimit.budget(nproc=256, owned=3, as_bytes=None, vmsize_bytes=17_000_000,
                            threads_max=31382, threads_total=100)
    assert out["threads-max"] == 31282
    assert out["binding"] == "nproc"
    out = threadlimit.budget(nproc=None, owned=3, as_bytes=None, vmsize_bytes=0,
                            threads_max=10, threads_total=9)
    assert out["binding"] == "threads-max"
    assert out["headroom"] == 1


def test_budget_zero_when_already_over_the_limit():
    out = threadlimit.budget(nproc=2, owned=3, as_bytes=None, vmsize_bytes=0)
    assert out["nproc"] == 0 and out["headroom"] == 0


def test_classify_names_the_layer_for_each_failure():
    got = threadlimit.classify(RuntimeError("can't start new thread"))
    assert got["kind"] == "thread" and got["errno"] == errno.EAGAIN
    assert got["layer"] == "pthread_create"
    assert "RLIMIT_NPROC" in got["limits"] and "RLIMIT_AS" in got["limits"]
    got = threadlimit.classify(BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable"))
    assert got["kind"] == "fork" and got["errno"] == 11 and got["layer"] == "fork"
    got = threadlimit.classify(ValueError("size not valid: 16384 bytes"))
    assert got["kind"] == "stack_size" and got["layer"] == "threading.stack_size"
    got = threadlimit.classify(OSError(errno.ENOMEM, "Cannot allocate memory"))
    assert got["kind"] == "memory" and got["errno"] == 12
    got = threadlimit.classify(KeyError("x"))
    assert got["kind"] == "other" and got["limits"] == ()


def test_parse_bash_fork_counts_retries_and_final_line():
    stderr = ("bash: fork: retry: Resource temporarily unavailable\n" * 4
              + "bash: fork: Resource temporarily unavailable\n")
    got = threadlimit.parse_bash_fork(stderr)
    assert got == {"retries": 4, "final": True, "lines": 5,
                   "message": "Resource temporarily unavailable"}
    assert threadlimit.parse_bash_fork("") == {"retries": 0, "final": False, "lines": 0,
                                                "message": ""}


def test_snapshot_and_plan_on_this_host():
    snap = threadlimit.snapshot()
    nproc = snap["limits"]["nproc"]
    assert nproc.soft is None or nproc.soft > 0
    assert snap["status"]["threads"] >= 1
    assert snap["owned"] >= snap["status"]["threads"]
    assert snap["threads_max"] is None or snap["threads_max"] > 0
    plan = threadlimit.plan(snap)
    assert plan["binding"] in (None, "nproc", "as", "threads-max")
    if plan["headroom"] is not None:
        assert plan["headroom"] >= 0
    assert plan["per_thread_bytes"] > 0


def test_threads_total_counts_every_uid(tmp_path: pathlib.Path):
    for pid, uid, threads in (("1", "1000", 2), ("2", "1000", 5), ("3", "0", 9)):
        proc = tmp_path / pid
        proc.mkdir()
        (proc / "status").write_text(
            f"Name:\tt\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\nThreads:\t{threads}\n")
    assert threadlimit.threads_total(proc_root=str(tmp_path)) == 16
    assert threadlimit.threads_total(proc_root=str(tmp_path / "missing")) == 0
