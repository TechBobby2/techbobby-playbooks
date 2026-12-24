# RecursionError: maximum recursion depth exceeded — two counters and the stack under them

CPython 3.12 prints one sentence for two different counters: the Python frame limit set by
`sys.setrecursionlimit()` and a fixed C-call limit, `C_RECURSION_LIMIT` (10,000 on an x86-64
release build). This playbook measures both, and the real thread stack that decides whether
the caller gets a `RecursionError` or the process gets SIGSEGV: 11 Python-limit cells + 6
edge cells, 8 C-call boundary cells, 6 thread-stack cells + the main-thread cell under
`ulimit -s 512` and 8 single cells, 20 frame-size cells (repr, json.loads, json.dumps,
pickle.dumps and a custom `__repr__` on four thread stacks), 4 alternate-signal-stack cells,
the `ulimit -s 512` jitter probe (540 band runs + gap and environment runs), 8
limit-direction cells, 3 RLIMIT_STACK thread cells, 6 suffix-less C-limit cells, 7
`sorted(key=...)` stack cells, 17 message cells, 4 uncaught + 2 caught traceback cells, 4
timing cells x 5 sessions x 9 rounds, 6 cost cells x 3 sessions x 15 rounds, and 38
quotations (14 documentation passages and 24 source lines) verified against the saved
copies. All on Linux 6.12.123-guest-1.2 (x86_64) with glibc 2.41 and CPython 3.12.16, every
cell repeated 5 times unless stated. `sandbox/recurguard.py` names the counter and estimates
the plain-list repr depth a thread stack can hold; `sandbox/quickfix.py` wraps a call.
80 pytest checks hold the records (59 replay, 21 live).

## Short answer

- **Two counters raise one exception.** The Python limit stopped pure-Python recursion
  after 998 nested calls at the default 1,000, after 999,998 at 1,000,000 and after 995 in
  a fresh thread (limit minus two, and three fewer in a thread). The fixed C limit stopped
  `repr()` at 9,997 levels, `json.loads()` at 9,998, `json.dumps()` at 9,997 and
  `pickle.dumps()` at 4,999 (two C entries per nested list); `copy.deepcopy()` rides the
  Python limit (498 at the default 1,000).
- **Raising the Python limit cannot move the C limit.** `repr()` at depth 9,997 raises the
  same repr error at limit 1,000,000 as at 1,000.
- **The suffix names the C caller; with no suffix, the failure depth decides.**
  `classify(exc)` maps the 17 recorded messages (11 distinct strings): `while getting the
  repr of an object`, `while getting the str of an object`, the three JSON phrases,
  `while pickling an object`, a suffix outside that map (`c-call-other`), and the
  suffix-less rows. A self-comparing `__lt__` stopped at failure depth 3,333 and a
  `__getattr__` loop at 4,999 whether the Python limit was 20,000 or 1,000,000
  (`c-call-no-suffix`); at the default 1,000 the Python counter fired at 1,000 frames
  (`python-frames`). C-to-Python re-entry recursion can arrive with no suffix at all
  (`__lt__`, `__getattr__`, `map`, a self-calling `__repr__`, `__add__`, `__bool__`,
  `__len__`, `__iter__`).
- **The stack under the guard decides between RecursionError and SIGSEGV.** `repr()` of a
  list nested 312 deep in a 64 KiB thread dies with SIGSEGV (signal 11, shell exit 139)
  before the C limit; the passing depth grows at 192 bytes per level for a plain list
  (reserve 30 levels), so the C limit needs about 1,880 KiB of stack. 32 KiB: 141 ok / 142
  crash; 1024 KiB: 5,431 / 5,432. The 8 MiB main thread reaches the C limit safely
  (9,996 ok, 9,997 RecursionError) for plain nested `repr()` only.
- **`ulimit -s 512` makes the main thread a band, not a frame.** Over 540 runs, every run
  passed at 2,666 and crashed at 2,708, with 20 mixed levels between; Linux x86-64
  subtracts a random offset below 8,192 bytes at exec, and environment strings add their
  own size (a 4,096-byte variable moved the band down 21.8 levels). On this glibc host a
  default `threading.Thread()` under `ulimit -s 512` inherited the 512 KiB limit and
  crashed at 2,702.
- **Frames per level differ by call.** `json.loads()` arrays and `json.dumps()` lists spend
  144 bytes per level, `pickle.dumps()` 208, a custom `__repr__` (Node) 656: a 512 KiB
  thread holds 790 nodes, not 2,701.
- **Mixed C/Python recursion has an exception.** A self-recursive `sorted(key=...)` died
  with signal 11 (shell 139) at limit 20,000 on the 8 MiB main thread and at the default
  limit 1,000 on a 2 MiB thread; lower limits raised `RecursionError` (1,500 on the main
  thread, 400 on the 2 MiB thread, 1,000 on an 8 MiB thread). The Python limit does stop a
  mixed cycle through `sorted`, `map` or `__getattr__` before the stack goes; do not raise
  it when one of them is in the cycle.
- **Lowering the Python limit does not protect the C path.** In a 512 KiB thread at limit
  100, `repr()` of a list nested 2,701 deep returned and 2,702 died with signal 11; the
  same thread at limit 90,000 reached 89,995 pure-Python calls with signal 0.
- **faulthandler prints on the main thread, not on the crashed worker.** The main thread
  under `ulimit -s 512` wrote `Fatal Python error: Segmentation fault`; a 64 KiB worker
  kept stderr empty because the alternate signal stack is per-thread (`sigaltstack()` in
  the enabling thread; a new worker reports flags 2, `SS_DISABLE`). Giving the worker its
  own 65,536-byte alternate stack made it print.
- **The uncaught traceback stops at 1,000 frames.** Repeated lines collapse after 3 to
  `[Previous line repeated 997 more times]`; a caught exception at limit 5,000 still held
  5,000 frames in `exc.__traceback__`. An exception in `__del__` and an uncaught exception
  in a thread both leave the process exiting 0.
- **Cost.** Reaching the default limit took 0.112 ms (p95 0.21 ms), limit 10,000 1.388 ms:
  0.1418 µs per Python frame. `classify(exc)` cost 0.564 µs on a message-only exception,
  44.811 µs on one raised at limit 1,000, 403.465 µs at 10,000 and 3,900.068 µs at
  100,000 (about 0.039 µs per frame walked); `depth_now()` 0.215 µs; `repr_list_estimate()`
  1.238 µs.

## What it measured

The Python frame limit, 11 cells x 5 runs (deepest call before RecursionError):

| Condition | Limit | Deepest call |
|---|---:|---:|
| default | 1,000 | 998 |
| `setrecursionlimit(10)` | 10 | 8 |
| `setrecursionlimit(50)` | 50 | 48 |
| `setrecursionlimit(200)` | 200 | 198 |
| `setrecursionlimit(2000)` | 2,000 | 1,998 |
| `setrecursionlimit(5000)` | 5,000 | 4,998 |
| `setrecursionlimit(10000)` | 10,000 | 9,998 |
| `setrecursionlimit(100000)` | 100,000 | 99,998 |
| `setrecursionlimit(1000000)` | 1,000,000 | 999,998 |
| new thread, default limit | 1,000 | 995 |
| new thread while main is 900 deep | 1,000 | 995 |

The C-call boundaries (8 operations, 5 runs per side, identical):

| Operation | Last ok | First RecursionError | Message suffix |
|---|---:|---:|---|
| `repr()` nested list | 9,996 | 9,997 | while getting the repr of an object |
| `str()` nested list | 9,996 | 9,997 | while getting the repr of an object |
| `json.loads()` arrays | 9,997 | 9,998 | while decoding a JSON array from a unicode string |
| `json.loads()` objects | 9,997 | 9,998 | while decoding a JSON object from a unicode string |
| `json.dumps()` list | 9,996 | 9,997 | while encoding a JSON object |
| `pickle.dumps()` list | 4,998 | 4,999 | while pickling an object |
| `copy.deepcopy()`, limit 1,000 | 498 | 499 | none (Python frames) |
| `copy.deepcopy()`, limit 10,000 | 4,998 | 4,999 | none (Python frames) |

Thread stack size against the depth where `repr()` of a plain nested list ends in SIGSEGV:

| Stack | Max ok | First SIGSEGV | Shell code |
|---|---:|---:|---:|
| thread, 32 KiB | 141 | 142 | 139 |
| thread, 64 KiB | 311 | 312 | 139 |
| thread, 128 KiB | 653 | 654 | 139 |
| thread, 256 KiB | 1,335 | 1,336 | 139 |
| thread, 512 KiB | 2,701 | 2,702 | 139 |
| thread, 1024 KiB | 5,431 | 5,432 | 139 |
| main thread, `ulimit -s 512` | 2,702 | 2,703 | 139 |

Bytes per level and the SIGSEGV boundary on four thread stacks (64 / 128 / 256 / 512 KiB):

| Call | B per level | Reserve | Max ok | First SIGSEGV |
|---|---:|---:|---|---|
| `repr()` | 192 | 30 | 311 / 653 / 1,335 / 2,701 | 312 / 654 / 1,336 / 2,702 |
| `json.loads()` array | 144 | 38 | 417 / 873 / 1,783 / 3,603 | 418 / 874 / 1,784 / 3,604 |
| `json.dumps()` list | 144 | 38 | 417 / 872 / 1,782 / 3,603 | 418 / 873 / 1,783 / 3,604 |
| `pickle.dumps()` list | 208 | 28 | 287 / 602 / 1,232 / 2,492 | 288 / 603 / 1,233 / 2,493 |
| custom `__repr__` (Node) | 656 | 9 | 91 / 191 / 390 / 790 | 92 / 192 / 391 / 791 |

The 17 message cells (11 distinct strings, 5 runs each, identical): the six named suffixes
above, `while getting the str of an object` (a `__str__` calling `str(self)`), three
suffixes outside the map (`in comparison`, `in __instancecheck__`,
`while calling a Python object`), the suffix-less Python frame limit at 1,000 frames, the
suffix-less C limit for a self-comparing `__lt__` at 3,333 frames and for a `__getattr__`
loop at 4,999 frames (at limit 20,000 and at limit 1,000,000), the too-low message from
`setrecursionlimit(1)` at depth 1, and the `__del__` and thread-uncaught cells.

Timing (4 cells x 5 sessions x 9 rounds, 45 samples each):

| Cell | median ms | p95 ms |
|---|---:|---:|
| reach RecursionError, limit 1,000 | 0.112 | 0.210 |
| reach RecursionError, limit 10,000 | 1.388 | 1.977 |
| `repr()` of a list nested 5,000 deep | 5.295 | 8.031 |
| `json.loads()` of 5,000 nested arrays | 1.023 | 1.963 |

Check cost (6 cells x 3 sessions x 15 rounds, 45 samples each; 200 calls a round for
`depth_now`, `classify()` on a message-only error and `repr_list_estimate()`, 100 for the
raised exceptions at 1,000 and 10,000, 20 at 100,000):

| Call | median µs | min to max µs |
|---|---:|---:|
| `recurguard.depth_now()` | 0.215 | 0.207 to 0.273 |
| `recurguard.classify(exc)`, message only | 0.564 | 0.551 to 0.831 |
| `recurguard.classify(exc)`, raised at limit 1,000 | 44.811 | 38.119 to 48.907 |
| `recurguard.classify(exc)`, raised at limit 10,000 | 403.465 | 379.154 to 453.619 |
| `recurguard.classify(exc)`, raised at limit 100,000 | 3,900.068 | 3,781.425 to 4,052.497 |
| `recurguard.repr_list_estimate()` | 1.238 | 1.189 to 1.673 |

## Run it

    python3 -m pytest tests -q      # 80 checks: the module, every recorded cell, the
                                    # quotations, a live re-run of the boundaries
    python3 probes/00_download_sources.py  # fetch the docs pages and record sha256
    python3 probes/01_host.py       # interpreter, stack limits, defaults
    python3 probes/02_pylimit.py    # 11 Python-limit cells + 6 edges
    python3 probes/03_climit.py     # 8 C-call boundaries
    python3 probes/04_stack.py      # 6 thread stacks + main cell + singles
    python3 probes/05_messages.py   # 17 message cells
    python3 probes/06_traceback.py  # uncaught and caught traceback shapes
    python3 probes/07_timing.py     # 4 timing cells x 5 sessions x 9 rounds
    python3 probes/08_budget.py     # 6 cost cells x 3 sessions x 15 rounds
    python3 probes/09_sources.py    # verify the 38 quotations (14 docs + 24 source lines)
    python3 probes/11_example.py    # recurguard.py CLI and explain() output
    python3 probes/12_quickfix.py   # the five Quick fix commands, replayed
    python3 probes/13_frames.py     # 20 frame-size cells
    python3 probes/14_faulthandler_stack.py  # 4 alternate-signal-stack cells
    python3 probes/15_ulimit_jitter.py       # 540 band runs + gap/env runs, ulimit -s 512
    python3 probes/16_limit_direction.py     # 8 cells: a low Python limit does not stop C recursion
    python3 probes/17_rlimit_thread.py       # RLIMIT_STACK inherited by a default thread
    python3 probes/18_no_suffix.py           # 6 cells: suffix-less C limit for __lt__ and __getattr__
    python3 probes/19_sorted_key_stack.py    # 7 cells: sorted(key=...) SIGSEGV at 2 MiB and 8 MiB

Requirements: Linux x86-64, CPython 3.12, pytest, bash for the `ulimit -s` main-thread
cells. No third-party packages. The live tests spawn child Python processes and lower
only their own thread stack size; nothing needs root or a network. `results/10_preexisting.json`
is the overlap check against the published posts; its probe is not part of this folder
because it reads the site's WordPress credential from the environment.

## Diagnose it

`sandbox/recurguard.py` is standard library only:

    report = recurguard.diagnose(exc)     # dict: cause, message, python_limit, failure_depth,
                                          # python_depth, stack_bytes, repr_list_depth_estimate,
                                          # c_limit, reaches_c_limit_estimate, advice
    print(recurguard.explain(exc))        # one log line
    python3 sandbox/recurguard.py --json  # the same report for the current process

`classify(exc)` reads the message suffix first: the six names in `CAUSE_BY_SUFFIX` map to
`repr-call`, `str-call`, `json-decode-array`, `json-decode-object`, `json-encode` and
`pickle`; any other suffix after the four words is `c-call-other`; the too-low message is
`limit-too-low`. With no suffix it calls `failure_depth(exc)`, which walks the traceback
and the frames below it: a depth more than 10 below `sys.getrecursionlimit()` is
`c-call-no-suffix`, otherwise `python-frames`. `depth_now()` counts the caller's Python
frames. `repr_list_estimate(thread_stack_bytes=None)` reads `threading.stack_size()` (0
means the soft `RLIMIT_STACK` of the main thread) and returns `stack_bytes`,
`repr_list_depth_estimate = stack_bytes // 192 - 30` (this host's plain-list repr only),
`c_limit`, `reaches_c_limit_estimate` and `stack_for_c_limit_bytes_estimate`.
`limit_effect(requested, thread_stack_bytes)` states that a Python limit change moves the
Python frame counter only and never bounds C recursion (for pure C nesting only: a mixed
cycle through `sorted`, `map` or `__getattr__` still trips the Python limit first).

    $ python3 sandbox/recurguard.py
    python limit 1000, depth now 3, headroom 997
    stack 8192 KiB -> plain-repr depth estimate 43660 (C limit 10000)
    cause: python-frames - the Python call depth reached sys.getrecursionlimit(): cut the depth or raise the limit; raising it does not bound C recursion or grow the stack
    (exit 0; exit 1 when the Python headroom is below 50 frames)

`explain(exc)` renders one line, e.g. for a caught suffix-less `__lt__` stop:

    RecursionError [c-call-no-suffix] python 3333/1000000 stack 8192 KiB plain-repr 43660: a C caller that passes no suffix reached the fixed C limit (failure depth well below the Python limit): cap the input depth or make the traversal iterative; the Python limit cannot move it

`sandbox/quickfix.py` wraps `call_guarded(fn, *args, fallback=None, **kwargs)` and
`guard(fallback)`; on `RecursionError` they log `recurguard.explain(exc)` and return the
fallback, letting every other exception through unchanged.

## What it cannot tell you

- **One host, one release build, one interpreter version.** Linux 6.12.123-guest-1.2
  (x86_64), glibc 2.41, CPython 3.12.16. No Windows, macOS, ARM, s390x, WASI, Py_DEBUG,
  ASan, free-threaded or musl builds, no third-party C extensions. `C_RECURSION_LIMIT` is
  a compile-time constant (10,000 on x86-64 release; 3,000 on Windows; 500 on Py_DEBUG) in
  3.12-3.13; Python 3.14 replaces the counter with a real stack-depth check and reports
  `Stack overflow (used ... kB)` (documented, not run here).
- **The 192-byte slope is plain-list `repr()` only.** A custom `__repr__` measured 656
  bytes per level; json and pickle have their own slopes and reserves. Mixed C/Python
  recursion with large frames is not covered: a self-recursive `sorted(key=...)` SIGSEGVed
  at limit 20,000 on the 8 MiB main thread and at limit 1,000 on a 2 MiB thread
  (`results/19_sorted_key_stack.json`).
- **The `ulimit -s 512` main-thread boundary is a band of about forty levels.** Linux
  x86-64 subtracts a random offset below 8,192 bytes from the initial stack pointer at
  exec (`results/15_ulimit_jitter.json`) and environment strings add their own size, so
  the five-run cell lands at different depths on different runs.
- **A documentation or source quotation is not a measurement.** Every number comes from
  the recorded JSON under `results/`; `sources/` holds the saved pages and source lines
  with sha256 in `sources/downloads.json`.
- **Python 3.13's ` in comparison` suffix is from the 3.13 source, not a run here.** On
  3.12 the same self-comparing `__lt__` arrives with no suffix; in 3.13 the frame entry
  decrements the C counter unchecked (`_Py_EnterRecursiveCallTstateUnchecked`), so the
  next checked call, `PyObject_RichCompare`, supplies that suffix.

Article: <https://techbobby.com/recursionerror-maximum-recursion-depth-exceeded-c-limit/>
