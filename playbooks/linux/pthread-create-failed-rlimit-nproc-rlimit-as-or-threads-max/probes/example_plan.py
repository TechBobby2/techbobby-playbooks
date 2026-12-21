"""Print which limit will refuse the next thread on this host.

Keep threadlimit.py next to this script (or on PYTHONPATH) and run it:
    python3 example_plan.py
"""
import threadlimit

snap = threadlimit.snapshot()
threads = threadlimit.threads_total()
plan = threadlimit.plan(snap, stack_bytes=None, arena=False, threads_total=threads)
print("owned threads:", snap["owned"])
print("threads-max:", snap["threads_max"], "threads now:", threads)
print("per thread, 8 MB stack, no arena:", plan["per_thread_bytes"] // 1024, "KiB")
print("headroom: nproc", plan["nproc"], "as", plan["as"], "threads-max", plan["threads-max"])
print("binding:", plan["binding"], "headroom:", plan["headroom"])
