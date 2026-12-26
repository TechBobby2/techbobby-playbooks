# PermissionError: [Errno 1] Operation not permitted — EPERM and the call sites that answer EACCES

One errno read through 52 fork-isolated cells, five runs each, on one Linux host: 24
capability-gated calls, 14 contrast calls and 14 filtered calls, plus the `eperm.py` module that
names the gate behind a `PermissionError`.

Article: <https://techbobby.com/permissionerror-errno-1-operation-not-permitted-eperm-not-eacces/>

## Short answer

- **errno 1 (`EPERM`) is a policy refusal, not a mode-bit one.** `EPERM` (1) and `EACCES` (13)
  both raise `PermissionError`, but `EACCES` is the errno of the mode-bit check and of three
  other call sites (a privileged port, a nice value, a ping group), and the call site picks
  which errno a failed capability check becomes.
- **A capability check and a seccomp filter both answer EPERM.** `CapEff`
  `0000000000000000` against 41 bounding bits: 24 capability-gated calls (`CAP_NET_RAW`,
  `CAP_SYS_NICE`, `CAP_CHOWN` and eleven more) returned `EPERM`; `ptrace(PTRACE_TRACEME)` and
  `process_vm_readv(getpid())` need no capability and still got `EPERM` from the filter, which
  likely answered `ENOSYS` (38) for five more calls.
- **Read three things before changing code: the errno, `CapEff` and the target's uid.**
  `kill(1, 0)` answered `EPERM` while `kill(ppid, 0)` answered ok; `EACCES` answered `open()` on
  a 0000 file, the ICMP datagram socket, `bind` on port 80 and `setpriority(-5)`; and
  `resource.setrlimit()` raised `ValueError` only after the kernel's `EPERM`.
- **Three sysctls read 1 here, and only two of them leave a path through the capability.**
  `unprivileged_bpf_disabled = 1` blocks `bpf(BPF_MAP_CREATE)` only while `CAP_BPF` is absent;
  `dmesg_restrict = 1` makes `klogctl(SYSLOG_ACTION_READ_ALL)` need `CAP_SYSLOG` (or
  `dmesg_restrict = 0`); `modules_disabled = 1` refuses `init_module` and `delete_module` even
  with `CAP_SYS_MODULE`.

## Run it

    python3 -m pytest tests -q

    25 passed in 0.26s

No third-party packages: the module and the tests use the standard library, and Python 3.12 is
enough. The tests replay the recorded JSON under `results/`, verify every quotation in
`sources/`, and run the CLI in child interpreters on a synthetic status text shaped like the
measured host (`uid 1000`, `CapEff 0`, 41 `CapBnd` bits, `Seccomp 2`, `NoNewPrivs 1`), so they
never need root, a capability or a host that matches the VM. The probes under `probes/` are the
harness that produced the records; they need Linux x86-64 with `/proc` and a uid that is not 0.

## Classify a PermissionError you already have

`sandbox/eperm.py` is standard library only. `decode()` reads a `CapEff`/`CapBnd` hex mask,
`parse_status()` reads `/proc/<pid>/status`, and `explain(exc, capability, status_text, context)`
turns any `BaseException` into the errno name, the gate and the next action: in `CapBnd` only,
add the capability; already in `CapEff`, suspect another gate; in neither, `CapBnd` needs a new
container or bounding set, not just granting inside this process. With `NoNewPrivs 1` it adds
that `setcap` is ignored on `execve()`.

    $ python3 sandbox/eperm.py
    EPERM (1): gate seccomp-or-capability
    EACCES (13): gate mode-bits
    ENOSYS (38): gate filter-enosys
    EROFS (30): gate other

    $ python3 sandbox/eperm.py --text "[Errno 1] Operation not permitted" --cap CAP_NET_RAW --status /proc/self/status
    EPERM (1): gate capability - add CAP_NET_RAW to this process (in CapBnd, not in CapEff); ...

`--json` prints one dictionary, and `--cap`, `--status` and `--context uid|port|nice|ping` take
the capability the manual page names, a status file and the EACCES call site.

## What it measured

52 cells, five runs each (260 fork-isolated calls), every cell identical in 5 of 5 runs: 31
`EPERM`, 4 `EACCES`, 5 `ENOSYS`, 12 ok.

| Group | Cells | What it holds |
|---|---:|---|
| Capability-gated | 24 | raw sockets, scheduling, chown, immutable flag, xattr, namespaces, time, ptrace, mknod, chroot, prlimit raise, BPF, klogctl, acct, init_module, delete_module |
| Contrast-only | 14 | ICMP datagram socket, `SCHED_OTHER`, `setpriority(-5)`, chown self, `kill(1, 0)` vs parent, pid-1 setpriority, prlimit lower, user xattr, port 80 vs port 0, open 0000 vs 0644 |
| Filter-sector | 14 | `ptrace(PTRACE_TRACEME)`, `process_vm_readv(self)`, `unshare(CLONE_NEWUSER)`, userfaultfd, perf_event_open, add_key, keyctl, request_key, io_uring_setup, clone3, personality, mbind, set_mempolicy, get_mempolicy |

- Host: Linux `6.12.123-guest-1.2`, glibc 2.41, CPython 3.12.16, x86-64, 4 CPUs, uid 1000.
  `CapEff 0000000000000000`, `CapBnd 000001ffffffffff` (41 bits, 17 capabilities named by the
  cells, all in CapBnd and none in CapEff), `Seccomp 2` with 1 filter, `NoNewPrivs 1`.
- Sysctls: `kernel.dmesg_restrict 1`, `kernel.unprivileged_bpf_disabled 1`,
  `kernel.modules_disabled 1`, `kernel.perf_event_paranoid 2`, `vm.unprivileged_userfaultfd 0`,
  `user.max_user_namespaces 0`, `net.ipv4.ping_group_range 1 0`.
- Spread pass (the latency standard, 10 cells x 5 sessions x 5 runs = 250 values, median µs with
  min to max): raw ICMP 2.23 (2.06 to 5.11), chown 1.33 (1.28 to 1.86), sched FIFO 1.06 (1.02 to
  1.92), immutable flag 3.63 (3.45 to 5.55), bind :80 3.87 (3.61 to 6.02), kill(1, 0) 1.02 (0.99
  to 1.37), setpriority(1, 0) 1.01 (0.98 to 1.36). The timing pass (450 values) is reference
  only and is never mixed with these.
- The five `ENOSYS` calls are built into this kernel (`/proc/config.gz`: `CONFIG_KEYS=y`,
  `CONFIG_IO_URING=y`; `clone3` is unconditional; all five `__x64_sys` handlers are in
  `/proc/kallsyms`), so the filter is the likely author — an inference, since no syscall trace was
  possible.
- `results/` holds the probe records (`01_host`, `02_cells`, `03_caps`, `06_sources`, `07_module`,
  `08_quickfix`, `10_snippets`, `12_timing`, `14_spread`, `15_chmod`, `16_setrlimit`,
  `17_modebits`, `18_kconfig`); `sources/` holds the 17 manual or Docker passages and 32 Linux
  6.12 or CPython 3.12.16 source line ranges they quote, with `downloads.json` (sha256).

## What it cannot tell you

- One host, one kernel, one sandbox. Another kernel or container, another capability set, an
  LSM (AppArmor, SELinux) or Docker's default seccomp profile byte-for-byte can change every
  row; a granted capability was not available here and was not tested.
- Two `explain()` examples come from a status text edited in the test rather than from a
  measured host: the raw socket with `CAP_NET_RAW` written into `CapEff` (`0000000000002000`) and
  the same capability cleared from `CapBnd`. The module code is exercised by the tests.
- `ENOSYS` from the filter is an inference from the kernel build config and kallsyms: strace is
  not installed here and `ptrace(PTRACE_TRACEME)` is refused, so no syscall trace was possible.
- chmod on `/etc/resolv.conf` answered `EROFS` first (a read-only overlay mount); the
  non-owner `EPERM` was measured on a root-owned 0444 file on the writable root tmpfs.
- The latency numbers describe refusals on an idle VM and are not a benchmark.

The repository's own code is MIT (see the repository `LICENSE`). The manual pages, Docker
documentation and Linux 6.12 / CPython 3.12.16 source extracts under `sources/` are third-party
material kept for quotation checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
