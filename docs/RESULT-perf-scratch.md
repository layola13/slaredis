# perf/slaredis-scratch — eliminate the last two per-call scratch buffers

Branch: `perf/slaredis-scratch`, started from the tree's then-current HEAD
`418b067a28da6d14a1990a03e37771a58b6bec2c` (2026-11-26). All work stayed on
that branch; the commit below is local (no push).

Tree: `/home/ctyun/sa_all/slaredis`. Every build, plugin install and test run
used `HOME=/home/ctyun/cb-perf-home`; the shared `/root` install was not
touched. Before each SLA build the tree's `.sla-cache` was removed and
`SLA_NO_FRESHNESS_CACHE=1` exported. The SLA plugin was installed into that
HOME only. The host `sa` is 0.1.11 (sci `55edbb0e`); the tree would not
flatten under it (`UnsupportedType` at the generated `src/main.sa:21`), so
both the baseline and the after binary were built with the same flattener-
fixed host `sa` from sci `739d936f` (`/home/ctyun/sci-739d936/zig-out/bin/sa`,
`sa build-exe src/main.sla`). Identical toolchain on both sides.

## Change

- `src/aof.sla`: `AofState.replay_buf: [u8; 4096]`, zero-filled once in
  `aof_state_new`; `aof_replay` now borrows `&AofState` and rewinds/reuses
  that one image for every 4096 B read chunk instead of declaring a
  `[u8; 4096]` local per chunk. Both call sites (poll `server.sla`, goroutine
  `gserver.sla`) pass the `AofState`.
- `src/server.sla`: new `PollState { hs: [u64;128], ins: [u32;128], rds:
  [u32;128] }` with `poll_state_new()`, created once in `run_server`;
  `poll_wait_round` borrows it and rewinds its slot index each chunk.
  `sa_std_net_poll_wait` writes `rds[0..n]` in full (std_net.zig lines
  422–439), and the staging walk writes `hs/ins[0..n]`, so no slot is read
  that the current chunk did not just write. Field pointers are hoisted once
  per call to avoid the known inline-`PTR_BYTE_ADD` consumed-register trap.

No command, reply, file format, ordering or cadence was changed.

## Performance — c50 GET/SET, 100 000 ops/round, P=16

`redis-benchmark` is not installed on this box, so measurement used a
raw-socket Python driver with 50 clients pipelining 16 commands per turn
(`/home/ctyun/cb-perf-home/bench_c50.py`). P=16 is needed to make the server
the bottleneck: without it the 50 Python request/reply threads cap both
sides near 50 % of a core and the harness, not the server, sets the rate.
One warmup round plus three measured rounds; medians of the three measured.
Each round starts a freshly restarted server with an empty dataset.

### Separate quiet windows (baseline 08:48–08:50, after 08:55–08:56 CST)

| scenario | baseline ops/s | after ops/s | baseline p99 ms | after p99 ms |
| --- | --- | --- | --- | --- |
| SET c50 | 20 811.97 | 25 640.39 | 6.663 | 6.141 |
| GET c50 | 22 304.05 | 23 188.40 | 6.341 | 6.348 |

Taken alone these look like a +23 % SET gain, but a baseline control rerun
in the later window returned 23 255 / 22 842 / 20 464 ops/s — the windows
differ by roughly 10 % (load average 2.15 at the baseline start vs 1.86 at
the after start). **That apparent gain is window variance, not the change.**

### Interleaved same-window A/B pair (08:57–08:58 CST, load 1.41)

Each rep runs baseline then after back-to-back, same harness, same ports,
three reps per command (`measure-paired/paired.txt`):

| scenario | baseline ops/s | after ops/s | delta | baseline p99 ms | after p99 ms | delta |
| --- | --- | --- | --- | --- | --- | --- |
| SET c50 | 21 767.63 | 21 748.34 | -0.1 % | 6.480 | 6.534 | +0.8 % |
| GET c50 | 23 872.46 | 23 291.98 | -2.4 % | 6.353 | 6.450 | +1.5 % |

**Conclusion: no measurable speedup.** Both deltas are inside the run-to-run
spread of the paired samples (SET 21.2–23.7 k, GET 20.8–24.5 k). The 2 048 B
per-round fill removed here is ~8 µs at the stated 4 ns/B; that is below the
noise floor of a c50 end-to-end run on this host. The change is still worth
keeping: it removes the full-size re-fill tax by construction, with no
behavioural difference. No speed claim is made from the separate-window
numbers.

## Behaviour gates

- **RESP replies byte-identical.** Fixed 28-command sequence (generic,
  hash, list, set, zset, wrongtype, error forms, inline, pipeline) captured
  as raw bytes on both binaries: `cmp` clean, both 713 bytes, sha256
  `96a264154db2c62ad288b819edbfeb2eed5175d39b346588d971e4dd1f6a67df`.
- **AOF file byte-identical.** Same fixed command sequence on a fresh
  `fsync=always` AOF (no time-dependent commands), stopped cleanly after the
  final flush: `cmp` clean, both 292 bytes, sha256
  `925e815ceb76b793a6d30a2c8bfa27795d39e745fe773045520b94449a0fbf53`.
  The restart/replay, truncated-tail and corrupt-file phases of the existing
  AOF suite also passed on the after binary.
- **Test suite green, failure NAME SET compared.** `tests/run_acceptance.sh`
  on the after binary: 137/137 (M0), 49/49 (listpack), 3/3 (AUTH nopass),
  13/13 (AUTH password), AOF suite all pass, `ACCEPTANCE ALL PASS`. The set
  of failing check *names* was extracted from every `FAIL` line of both runs
  and compared as a set, not by totals: baseline `{}` = after `{}` (both
  empty; `diff` clean). Same totals too: 137/49/3/13, zero failures, both
  sides.

Raw measurements and captures are in `/home/ctyun/cb-perf-home/measure-{baseline,after,paired}/`.
