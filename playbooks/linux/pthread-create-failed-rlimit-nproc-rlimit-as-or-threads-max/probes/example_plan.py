"""Print which limit will refuse the next thread on this host.

Keep threadlimit.py next to this script (or on PYTHONPATH) and run it:
    python3 example_plan.py
"""
import threadlimit


def stack_label(stack_bytes):
    """The stack size the plan priced, for the printed line."""
    if stack_bytes is None:
        return "unlimited"
    if stack_bytes >= 1024 * 1024 and stack_bytes % (1024 * 1024) == 0:
        return f"{stack_bytes // (1024 * 1024)} MB"
    if stack_bytes >= 1024 and stack_bytes % 1024 == 0:
        return f"{stack_bytes // 1024} KiB"
    return f"{stack_bytes} B"


snap = threadlimit.snapshot()
threads = threadlimit.threads_total()
# stack_bytes=None: plan() takes the RLIMIT_STACK soft limit the snapshot read.
plan = threadlimit.plan(snap, stack_bytes=None, arena=False, threads_total=threads)
soft_stack = snap["limits"]["stack"].soft if "stack" in snap["limits"] else None
print("owned threads:", snap["owned"])
print("threads-max:", snap["threads_max"], "threads now:", threads)
print(f"per thread, {stack_label(soft_stack)} stack, no arena:",
      plan["per_thread_bytes"] // 1024, "KiB")
print("headroom: nproc", plan["nproc"], "as", plan["as"], "threads-max", plan["threads-max"])
print("binding:", plan["binding"], "headroom:", plan["headroom"])
