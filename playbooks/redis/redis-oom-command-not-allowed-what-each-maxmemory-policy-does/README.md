# Redis OOM command not allowed: what each maxmemory-policy does

Eight policies under one 8 MiB ceiling, fifteen thousand 1 KiB writes each, five runs per cell on a
fresh Redis 6.2.14 server, plus a 60,000-member `SADD`, one replica and a module that turns the
refusal into a decision.

## Short answer

- **The reply names a condition, not a cause.** `OOM command not allowed when used memory >
  'maxmemory'` arrives on the write that would cross the ceiling, while `used_memory` still sits at
  or under it: 16 bytes short in four of the five runs. The policy in force decides whether the
  write is refused or eviction makes room.
- **The candidate set decides the refusal, not the free memory.** With no TTL on any key,
  `noeviction` and all four `volatile-*` policies accepted the same 6,971 writes and refused the
  next one; the three `allkeys-*` policies accepted all 15,000 and evicted 8,029 keys.
- **A `volatile-*` policy with no TTL key left is `noeviction` with another name in `INFO`.**
  Starting from 3,000 TTL keys and 3,000 permanent keys, each `volatile-*` policy accepted 3,941
  more permanent writes, evicted all 3,000 TTL keys and then refused with the same reply.
- **`maxmemory` is compared against `used_memory`, not RSS and not the dataset field.** At the
  refusal the dataset was 88.8% of the ceiling and the overhead 11.2%; the per-key overhead is
  88.2 bytes at 64 B, 1 KiB and 10 KiB values alike. After `FLUSHALL`, `used_memory` was 627,112
  bytes while RSS was still 12,300,288.
- **A replica ignores its own ceiling by default** (`replica-ignore-maxmemory yes`): it held
  8,367,880 bytes against a 4 MiB ceiling with 0 evictions. With the flag off and `allkeys-lru`
  set, it evicted 2,821 keys and ended at 2,177 while the master held 5,001.
- **The ceiling is checked between commands, not while one runs.** A single 60,000-member `SADD`
  drove `used_memory_peak` 1,798,592 bytes past the ceiling under `noeviction` (refused) and
  4,488,656 bytes past it under `allkeys-lru` (accepted, 1,908 keys evicted).

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    116 passed

The client is `redis==8.1.0` with `pytest==8.3.4` on Python 3.12. Eight of the 116 tests start
`vendor/pkg/redislite/bin/redis-server`, the 6.5 MB Redis 6.2.14 binary unpacked from the
redislite 6.2.912183 wheel; without that binary the other 108 pass and those eight are skipped.
The probes under `probes/` need Linux and a unix socket. Run them in the article's order; each
writes its record under `results/`:

    for n in 01_host 02_first_oom 03_policies 04_volatile 05_sampling 06_memory 07_replica \
             08_sources 09_commands 10_writesize 11_frag_relation
    do
        python3 "probes/$n.py" || exit 1
    done

## Classify an OOM reply you already have

`oomguard.classify()` sorts the reply into four shapes, and `oomguard.state()` returns one of five
states from the memory section of `INFO`. `diagnose()` writes the state as one operator sentence.
Its output on the recorded first refusal (`results/02_first_oom.json`):

    $ python3 -c "import sys, json; sys.path.insert(0,'sandbox'); import oomguard as og; m=json.load(open('results/02_first_oom.json'))['runs'][0]['memory']; print(og.classify(\"-OOM command not allowed when used memory > 'maxmemory'.\"), og.state(m), '|', og.diagnose(m))"
    refused refusing | noeviction refuses writes at 100.0% of the ceiling (8,388,592 of 8,388,608 bytes)

The five states and what separates them:

| State | Condition read from `INFO` | What to do |
|---|---|---|
| `no-ceiling` | `maxmemory` is 0 | The limit is the host, not Redis |
| `room` | headroom wider than 64 KiB plus `write_bytes` | This reply did not come from this server's ceiling check |
| `evicting` | at or over the ceiling and `evicted_keys` has moved | Retry, bounded by attempts and a deadline |
| `refusing` | at or over the ceiling and nothing can be evicted | Stop; free keys, lower the dataset, or raise the ceiling |
| `volatile-no-candidate` | a `volatile-*` policy with no key carrying a TTL | Nothing to evict under this policy; add a TTL or change the policy |

The reply itself takes four shapes (`refused`, `script-refused`, `transaction-discarded`,
`not-oom`): a write inside `MULTI` is refused while queued and `EXEC` answers `Transaction
discarded because of previous errors`, which carries no `OOM` marker. A write inside a script
keeps the marker but raises the client's generic response error.

The size of the refused command matters when `INFO` is read after it. A 2,097,152-byte value
refused with 1,072,016 bytes under an 8 MiB ceiling leaves 1,071,744 bytes of headroom once its
input buffer is released, and the 60,000-member `SADD` leaves 1,071,936. Passing `write_bytes`
keeps that headroom from reading as another instance's reply; passing one larger than the
command actually held turns the other way and reads a real other-instance reply as `refusing`.
For a command with tens of thousands of arguments pass the peak it reached over the ceiling
(2,830,664 for that `SADD`, against 828,916 bytes on the wire), not its wire size.

## What it measured

Eight policies, 15,000 writes of a 1 KiB value against an 8 MiB ceiling, no TTL on any key, five
runs per policy:

| Policy | What it removes | Writes accepted | Keys stored | Evicted or refused |
|---|---|---|---|---|
| `noeviction` | nothing | 6,971 | 6,971 | refused |
| `allkeys-lru` | least recently used key | 15,000 | 6,971 | 8,029 evicted |
| `allkeys-lfu` | least frequently used key | 15,000 | 6,971 | 8,029 evicted |
| `allkeys-random` | a random key | 15,000 | 6,971 | 8,029 evicted |
| `volatile-lru` | least recently used key with a TTL | 6,971 | 6,971 | refused |
| `volatile-lfu` | least frequently used key with a TTL | 6,971 | 6,971 | refused |
| `volatile-random` | a random key with a TTL | 6,971 | 6,971 | refused |
| `volatile-ttl` | key with the shortest TTL left | 6,971 | 6,971 | refused |

The four `volatile-*` policies with 3,000 TTL keys and 3,000 permanent keys beside them: each
accepted 3,941 permanent writes, evicted all 3,000 TTL keys, and refused with 0 TTL keys left.
A single 2 MiB write against that state was refused under `volatile-lru` after its 200 TTL keys
were evicted, and accepted under `allkeys-lru` after evicting 3,010 keys.

`volatile-ttl` ranks only what `maxmemory-samples` draws. With 20 short-TTL keys among 6,765, the
median number of those 20 evicted was 3 at 3 samples, 3 at 5, 11 at 10, 19 at 50 and all 20 at
200. With three age bands and 898 forced evictions, the middle band lost 307 keys at 3 samples,
50 at the default 5, and 0 at 10, 50 and 200. Under a 1,500-key scan with 600 hot keys,
`allkeys-lfu` kept all 600 in every run and `allkeys-lru` kept a median of 410 (range 273 to 502).

Memory accounting: the slope of `used_memory` over key count is 1,112.2 bytes for a 1 KiB value,
of which 88.2 bytes is per-key overhead at every size. At a 1 MiB ceiling the empty server is
already 576,560 bytes (55.0%), and 378 keys fit. After `FLUSHALL`, `used_memory` fell to 627,112
bytes while RSS stayed at 12,300,288 and `mem_fragmentation_ratio` printed the pre-flush pair
(1.47) for up to 100 ms before settling at 19.61 (12,300,288 / 627,112). Across the 15 raw
replies, the printed ratio equalled RSS over `allocator_allocated` in 15 and RSS over live
`used_memory` in 3.

`INFO errorstats` counted 23 `OOM` replies and one `EXECABORT` in the command series; 22 of 36
commands were refused at the ceiling and 14 still answered, including `GET`, `SCAN`, `DEL`,
`EXPIRE` and `CONFIG SET`. `SORT` without `STORE` was refused because it carries `denyoom`.

## What it cannot tell you

- One host, one Redis build: 6.2.14 from the redislite 6.2.912183 wheel with the libc allocator,
  Linux 6.12.118-guest-1.2, Python 3.12.16 and redis-py 8.1.0. A jemalloc build reports different
  RSS and fragmentation, so the 7.3 figures belong to this binary.
- Redis 7.0 and later differences (the read-only `SORT_RO`, the shared replication buffer, and the
  `allkeys-lrm` / `volatile-lrm` names the current eviction page lists) come from documentation,
  not from a run; this 6.2 binary refuses those two names.
- No cluster, no AOF loading, no promoted replica, no fork during eviction, and no real
  out-of-memory kill. The 100 ms `cronUpdateMemoryStats()` sample is observed by timestamp, not
  instrumented.
- The policy table and the volatile pool come from five runs each at one 8 MiB ceiling; the RSS
  and fragmentation records are five runs of one 1 MiB fill-and-flush cycle.

The folder here is the article's download: eleven probes, the module, its tests, the recorded JSON
and the two documentation pages. The same files as a zip:
<https://techbobby.com/wp-content/uploads/2026/12/redis-maxmemory-records-1.zip>.

Article: <https://techbobby.com/redis-oom-command-not-allowed-what-each-maxmemory-policy-does/>
