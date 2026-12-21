# pthread_create failed: RLIMIT_NPROC, RLIMIT_AS or threads-max?

A harness that fills a thread quota to refusal in 40 cells on Linux 6.12.123-guest-1.2 with
glibc 2.41 and CPython 3.12.16, seven fresh worker processes per cell (280 runs) plus 180
stability runs and 14 arena-heap repeats, a `threadlimit` module that reads
`/proc/self/limits`, `/proc/self/status` and the per-UID thread count and names the binding
limit, and 46 pytest checks that hold the recorded results still.

## Short answer

- **The refusal is one errno, EAGAIN (11), printed four ways.** `threading.Thread.start()`
  raises `RuntimeError: can't start new thread`; `os.fork()` and `subprocess.run()` raise
  `BlockingIOError: [Errno 11] Resource temporarily unavailable`; `pthread_create(3)` returns
  11 with no message; bash prints `bash: fork: retry: Resource temporarily unavailable` four
  times and exits 254. None of them names the limit.
- **RLIMIT_NPROC counts threads per real UID in its user namespace, not per process.** The uid
  already owned 3 threads in this sandbox (shell, runner, worker main): limit 256 gave 253 new
  threads, 64 gave 61, 32 gave 29, 8 gave 5 and 2 gave none. created = limit − owned in every
  cell. A 64 KiB stack under RLIMIT_NPROC 32 still stopped at 29.
- **RLIMIT_AS counts every thread's stack mapping first.** With `MALLOC_ARENA_MAX=1` a 128 MB
  address-space cap fitted 13 threads at the 8 MB stack, 108 at a 1 MB stack and reached the
  per-UID ceiling of 253 at 32 KiB. A thread that calls malloc can also take a 64 MiB glibc
  arena heap: with arenas uncapped the 128 MB cell gave 13 threads in six runs and 5 in one.
- **threads-max, pid_max, cgroup pids.max, systemd TasksMax and the uid 0 exemption were not
  reached.** They are quoted from the manuals and kernel source as documentation only; this
  host read threads-max 31,382, pid_max 32,768 and max_map_count 65,530. The limits this
  harness lowered were RLIMIT_NPROC (inherited 256/256) and RLIMIT_AS.
- **The per-UID count is the caller's PID namespace view.** RLIMIT_NPROC itself is counted per
  real UID in the user namespace, so a container that shares its host's user namespace can
  own more threads than its `/proc` lists: `budget()` undercounts there. `threads_total()`
  reads only the PID namespace too, so the threads-max headroom it prints is an upper bound
  in a container.

## What it measured

Every cell runs in a fresh Python process that records `/proc/self/status`, the uid's thread
count and the maps, lowers its own limits and fills threads until `start()` raises; 39 of the
40 cells gave the same answer in all seven runs.

| Limit set | Threads created | First failure | Cell |
|---|---:|---|---|
| RLIMIT_NPROC 256 (inherited), 8 MB stack | 253 | `RuntimeError: can't start new thread` | `nproc_default` |
| RLIMIT_NPROC 64 | 61 | `RuntimeError: can't start new thread` | `nproc_64` |
| RLIMIT_NPROC 32 | 29 | `RuntimeError: can't start new thread` | `nproc_32` |
| RLIMIT_NPROC 8 | 5 | `RuntimeError: can't start new thread` | `nproc_8` |
| RLIMIT_NPROC 2, below the uid's 3 threads | 0 | `RuntimeError: can't start new thread` | `nproc_2` |
| RLIMIT_NPROC 32, 64 KiB stack | 29 | `RuntimeError: can't start new thread` | `nproc_32_stack_64k` |
| RLIMIT_AS 64 MB, 8 MB stack | 5 | `RuntimeError: can't start new thread` | `as_64m_stack_8m` |
| RLIMIT_AS 128 MB, 8 MB stack, `MALLOC_ARENA_MAX=1` | 13 | `RuntimeError: can't start new thread` | `as_128m_stack_8m` |
| RLIMIT_AS 256 MB, 8 MB stack, `MALLOC_ARENA_MAX=1` | 29 | `RuntimeError: can't start new thread` | `as_256m_stack_8m` |
| RLIMIT_AS 128 MB, 1 MB stack, `MALLOC_ARENA_MAX=1` | 108 | `RuntimeError: can't start new thread` | `as_128m_stack_1m` |
| RLIMIT_AS 128 MB, 256 KiB stack | 253 | `RuntimeError: can't start new thread` | `as_128m_stack_256k` |
| RLIMIT_AS 128 MB, 64 KiB stack | 253 | `RuntimeError: can't start new thread` | `as_128m_stack_64k` |
| RLIMIT_AS 128 MB, 32 KiB stack | 253 | `RuntimeError: can't start new thread` | `as_128m_stack_32k` |
| RLIMIT_AS 128 MB, 8 MB stack, arenas uncapped | 13 (5 in one run) | `RuntimeError: can't start new thread` | `as_arena_default_128m_8m` |
| RLIMIT_AS 256 MB, 8 MB stack, `MALLOC_ARENA_MAX=2` | 21 | `RuntimeError: can't start new thread` | `as_256m_arena_max2_8m` |
| RLIMIT_AS 256 MB, 8 MB stack, arenas uncapped | 5 | `RuntimeError: can't start new thread` | `as_256m_arena_default_8m` |

Address space one thread adds, from the 10-thread cost cells:

| Stack and arena setting | VmSize per thread | Arena heaps | Cell |
|---|---:|---:|---|
| 8 MB, arenas uncapped | 73,748.0 kB | 10 | `cost_8m_arena` |
| 1 MB, arenas uncapped | 66,580.0 kB | 10 | `cost_1m_arena` |
| 8 MB, `MALLOC_ARENA_MAX=2` | 14,765.6 kB | 1 | `cost_8m_arena2` |
| 8 MB, `MALLOC_ARENA_MAX=1` | 8,212.0 kB | 0 | `cost_8m_noarena` |
| 1 MB, `MALLOC_ARENA_MAX=1` | 1,044.0 kB | 0 | `cost_1m_noarena` |
| 64 KiB, `MALLOC_ARENA_MAX=1` | 84.0 kB | 0 | `cost_64k_noarena` |

At the ceiling of RLIMIT_NPROC 32 (29 new threads), seven APIs give the same errno 11:

| Failure path | Result | Cell |
|---|---|---|
| `os.fork()` | `BlockingIOError: [Errno 11] Resource temporarily unavailable` | `path_fork` |
| `subprocess.run(['/bin/true'])` | `BlockingIOError: [Errno 11] Resource temporarily unavailable` | `path_subprocess` |
| `_thread.start_new_thread()` | `RuntimeError: can't start new thread` | `path_start_new_thread` |
| `libc.pthread_create()` | returns `11` | `path_pthread_ctypes` |
| `ThreadPoolExecutor(max_workers=1).submit()` | `RuntimeError: can't start new thread` | `path_threadpool` |
| `asyncio.to_thread()` | `RuntimeError: can't start new thread` | `path_asyncio_to_thread` |
| `asyncio.sleep(0.01)` | completes (needs no thread) | `path_asyncio_sleep` |

bash at the ceiling (`ulimit -u 4`) printed five stderr lines (four `fork: retry:` lines and
the final `bash: fork: Resource temporarily unavailable`), exited 254, and the gaps between
the lines doubled: 1,000.3, 2,000.2, 4,000.2 and 8,000.2 ms over five timed runs (median
15,003.2 ms). Freeing threads under RLIMIT_NPROC 32 returned 10 of 10 slots; under RLIMIT_AS
128 MB (1 MB stack) freeing one thread allowed one new thread, with VmSize 130,192 kB before
the free and 130,176 kB after it.

`results/05_stability.json` holds 30 more runs of six headline cells (180 runs) with the same
answer as the seven-run record; `results/07_arena_heaps.json` holds 14 repeats of the 128 MB
uncapped cell (13 runs without an arena heap at 13 threads, one run with a heap at 5).

## Run it

    python3 -m pytest tests -q

    46 passed in 0.48s

The 46 checks are 38 replay tests (the module, every recorded cell, the bash timings, the
source quotations and the stability record) and 8 live cells. Only `pytest` is needed; the
live cells start fresh worker processes as the current user and lower only their own limits,
with no network and no root.

One probe, to reproduce one part of the record:

    python3 probes/01_host.py         # kernel, glibc, limits, sysctls, bash ulimit
    python3 probes/02_cells.py        # all 40 cells, 7 runs each
    python3 probes/02_cells.py nproc  # only the named group, merged into the record
    python3 probes/03_sources.py      # verify the 19 documentation quotations
    python3 probes/04_bash_retry.py   # time bash's five stderr lines over 5 runs
    python3 probes/05_stability.py    # 30 more runs of six headline cells
    python3 probes/06_example.py      # record probes/example_plan.py
    python3 probes/07_arena_heaps.py  # 14 repeats of the 128 MB uncapped cell

`probes/example_plan.py` prints the reading the article shows; `probes/example_ceiling.sh`
prints the same limits from bash.

## Read the ceiling before the next thread

`sandbox/threadlimit.py` is one file with no dependencies. `snapshot()` reads the limits, the
status and the uid's thread count; `plan()` divides the headroom by the per-thread cost and
names the binding limit:

    $ PYTHONPATH=sandbox python3 probes/example_plan.py
    owned threads: 3
    threads-max: 31382 threads now: 3
    per thread, 8 MB stack, no arena: 8212 KiB
    headroom: nproc 253 as None threads-max 31379
    binding: nproc headroom: 253

That is the recorded output, taken in a shell that also held the runner and the script; your
count includes whatever else your uid runs, and the stack label on the third line is computed
from this host's RLIMIT_STACK (8 MB here; a host that leaves it unlimited prints "unlimited").
`thread_cost_bytes(stack, arena)` is the stack plus 20 KiB, plus the 64 MiB arena when one is
in play; a `None` stack means RLIMIT_STACK is unlimited and costs the documented 2 MiB default
(4 MiB on POWER and Sparc-64). `plan(snap, stack_bytes=None)` reads the same name differently:
there `None` is an override that takes the RLIMIT_STACK soft limit the snapshot read, and only
an unlimited snapshot value reaches `thread_cost_bytes()` as `None`. If the program sets its
thread stack with `threading.stack_size()`, that size — not RLIMIT_STACK — is what each new
thread costs, so pass it as `stack_bytes`. `classify(exc)` names the layer from an exception:

    $ PYTHONPATH=sandbox python3 -c "import threadlimit
    print(threadlimit.classify(RuntimeError(\"can't start new thread\")))"
    {'kind': 'thread', 'errno': 11, 'layer': 'pthread_create', 'limits': ('RLIMIT_NPROC', 'RLIMIT_AS', 'threads-max', 'pid_max')}

## What it cannot tell you

- **One host, one kernel, one glibc, one CPython, one uid.** Linux 6.12.123-guest-1.2 (x86_64),
  glibc 2.41, CPython 3.12.16, 4 CPUs, uid 1000. Other kernels, glibc or Python builds, macOS
  and Windows were not tested.
- **Not reached, documentation only.** threads-max, pid_max, cgroup pids.max (no
  `/sys/fs/cgroup` in this sandbox), systemd TasksMax and the uid 0 / CAP_SYS_RESOURCE
  exemption were quoted from the manuals and kernel source, never reached by a run. The
  limits.conf, systemd unit, Docker and Kubernetes settings in the article were not run here.
  Docker commonly runs as uid 0, which `setrlimit(2)` exempts from RLIMIT_NPROC, so there the
  cgroup `--pids-limit` is the limit that binds.
- **Your ceiling is limit minus your own thread count.** The per-UID count includes whatever
  else the user runs; the cells recorded 3 (shell, runner, worker main). In a container that
  shares its host's user namespace, take the owned count on the host: the `/proc` sum in this
  module undercounts there and the nproc headroom is too high.
- **One cell is not stable.** `as_arena_default_128m_8m` gave 13 threads in six runs and 5 in
  one, because the 64 MiB arena retry succeeds only on an aligned address; the 14 repeats in
  `results/07_arena_heaps.json` split the same way.
- **The live checks follow this host's limits.** The address-space cells stop at the division
  of the cap by the per-thread cost, starting from the process's VmSize before the cell and the
  thread stack RLIMIT_STACK gives at program start (8 MB on the recorded host; a runner with a
  16 MB limit fits 6 threads where this host fits 13). The live tests therefore price a thread
  from the host's stack limit and compare against the division from the base the run measured,
  with one thread either side for the 1 MB stack cell and for an unlimited stack limit. The
  per-UID live cell compares against `limit − owned` for the same reason.
- **Durations belong to this host.** The bash gaps are the median of five runs here; the tests
  and counts are the portable part.

The JSON every figure here was rendered from, the harness, the module and the same tests are in
the article's records archive. Quoted lines come from man-pages 6.20, Linux kernel
documentation, Linux 6.12 kernel source and glibc 2.41 source, kept under `sources/` with their
SHA-256 in `sources/downloads.json`.

Article: <https://techbobby.com/pthread-create-failed-rlimit-nproc-rlimit-as-or-threads-max/>
