# RESULT-SLAREDIS-FIX-E — Lane E: AOF-on SET/INCR stalls (async rewrite attempted)

Box 25024, base = lane-b `4fabcbe`. Coordinator ruling received: implement
**async rewrite** (append pause + pending + tmp sync + rename + reopen +
ordered drain; trigger, output bytes, fsync modes unchanged); verdict scaling
**everysec vs everysec**; verification list as acceptance gates.

**Final honest outcome: no shipped patch.** A complete async-rewrite
implementation was built on `slaredis-laneE`, then rejected for delivery
because it **passed correctness verification but did not improve the targeted
scenario**, and the earlier attribution was insufficiently precise. Nothing in
`patches/` for Lane E. Failed approaches reverted; `slaredis-laneE` retains
scratch evidence only.

## 1. Confirmed facts (measured)

- Disk `fdatasync` on this box: p50 ~5.5 ms, p99 ~8.2 ms, max ~8.9 ms
  (200 samples, `/tmp`; ~5.3 p50 / ~7.2 p99 on `/content`); overlay fs.
- Baseline B (lane-b) SET/INCR P=16 + everysec p99 ~8–9 ms; P=16 AOF-on
  throughput legs still FAIL; verdict scaling tested dual.
- Baseline rewrite instrumentation (throwaway scratch): `aof_rewrite` fires
  ~4× per 100 k appended ~1 MiB; per rewrite ~5.4–6.7 ms total; temp
  `fdatasync` ~4.9–6.1 ms; serialize + append + rename ~0.5 ms. Trigger =
  `size >= base + 1 MiB && size >= base*2`; periodicity in a single-key
  benchmark ~1 MiB appended. Appends per exec pass are grouped; per-pass
  writes ~2 µs mean; `aof_tick_sync` everysec not active in short runs;
  event-loop probe shows `aof_rewrite_poll` returns without blocking.
- Scratch **no-rewrite control** (auto-rewrite `if false`, NOT shipped):
  SET P16 ~502–562 k vs base ~450–470 k; p99 ~2.5–2.8 vs ~8–9;
  INCR P16 ~510–575 k vs base ~455–526 k; p99 ~2.2–3.3 vs ~8–9.
  This proves removing rewrite *would* help, not that a semantic-preserving
  async rewrite *alone* recovers it.
- Verdict scaling **everysec vs everysec** (fresh measurements; 3 measured
  rounds + warmup; not substituted for full bench):
  - Redis appendonly=yes + appendfsync=everysec baseline.
  - SET P16 Redis ~0.575 M, B ~0.442 M, async ~0.442 M; p99 Redis ~2.45,
    B ~9.06, async ~9.06 ms-style readings; B verdict FAIL; async FAIL.
  - INCR P16 Redis ~0.719 M, B ~0.495 M→0.463 M, async ~0.463 M;
    p99 Redis ~1.89, B ~8.74, async ~8.57; B verdict FAIL; async FAIL.
  - (Numbers fluctuate; B→async B/A ~1.03 SET, ~0.94 INCR — no improvement.)
- appendonly-off references remain in round-1 Lane D tables; not used for
  this lane's verdict per coordinator ruling.

## 2. Async rewrite implementation (built + verified, not shipped)

Implemented against a scratch tree `slaredis-laneE` (also `/tmp/laneE-*`
scratch) on top of lane-b:

- `AsyncRewriteJob { tmp, dst, data, done, ok }`; `AofState` fields
  `rewriting`, `rewrite_pending`, `rewrite_job`, `rewrite_handle`,
  `rewrite_snapshot_len`.
- `aof_flush_pending` / `aof_flush_write`: while `rewriting`, append chunks
  accumulate in order in `rewrite_pending`; nothing is written to live file;
  `pending` ordering vs snapshot preserved; **fsync=always per-pass branch
  added**: held appends cause wait-for-in-flight → `aof_rewrite_poll` →
  `aof_sync_now` before returning; fsync=no/everysec simply hold.
- `aof_rewrite_async_start`: called only where `aof_rewrite` was called by
  auto rewrite; trigger **not changed**; `aof_flush_pending` first; snapshot
  `dataset_serialize`; flushed pre-snapshot appends reflected; close live
  handle; spawn `go aof_rewrite_worker`; tmp `<path>.rewrite.tmp`.
- `aof_rewrite_worker`: write tmp + `sa_fs_file_sync_data` + `sa_fs_rename`
  over live; tmp removal on failure; `done` last; `ok`. (Verified `VEC_AS_PTR`
  + len hoisting for checker shape.) On any failure `ok=0`; event-loop
  reopen original/live file; temp cleanup in worker; `broken` latch on
  reopen/write/drain failures; rename failure nonfatal unless reopen/drain
  fails (matches `aof_swap_in`); nothing renamed-over lost; no truncated-tail
  or corrupt changes.
- `aof_rewrite_finish`: reopen append; on rename success `size=base_size=
  snapshot_len`, `unsynced=0`, `last_sync_ms=now`; on rename failure retain
  size/base; **ordered drain** `rewrite_pending` merged in order into
  append file, `size/unsynced += len`; `rewriting=false`, handle/job reset;
  `aof_rewrite_queued`.
- `aof_rewrite_poll`: nonblocking check `done`; when done `sa_task_join`
  (worker already finished), `Box::from_raw` + drop job, finish; inserted
  into `aof_tick`; auto trigger gated on `!rewriting`. `aof_tick_sync`
  returns without syncing while rewriting; `aof_sync_now` guard while
  rewriting; rename ordering + no append loss.
- `aof_rewrite_sync`: original `aof_rewrite` body preserved for synchronous
  rewrite path. `aof_rewrite_sync_wait`: **BGREWRITEAOF preserved**:
  if rewriting, first `aof_flush_write` currently staged records into queue;
  `sa_task_join`; `aof_rewrite_finish`; then `aof_rewrite_sync`. `aof_rewrite`
  wrapper routes `st.rewriting` to `aof_rewrite_sync_wait`, else
  `aof_rewrite_sync`. `aof_rewrite_sync_wait` avoids recursive
  `aof_flush_pending`. No `match`, no `OPTION_TAKE`, no `JoinHandle`
  pattern trigger (see §4).
- `fsync=no`, `fsync=everysec`, `fsync=always` paths preserved; original
  append bytes untouched; no checker/compiler/SAB/goroutine changes.

**Verification on scratch async build** (E2 plugin + `--release-fast
--no-incremental`, poll; repo build command; NOT shipped):

- Acceptance `tests/run_acceptance.sh`: M0 137/137, listpack 49/49,
  AUTH 3/3 + 13/13, AOF all phases, `ACCEPTANCE ALL PASS`; sorted ok-name
  set identical (209 lines). Run after rebuilding + rechecking; logs
  `results/acceptance-laneE-async*.log`.
- **Independent byte-identity gate** (`harness/bytegate.py`, base lane-b vs
  async scratch): replies 718 B identical; AOF 1019 B identical modulo
  synthesised PEXPIREAT timestamps; PASS.
- **7-byte fragmented mixed stream** in byte gate.
- **Kill + restart replay** acceptance; **truncated-tail tolerated**;
  **corrupt mid-file → exit 69**.
- **SIGKILL during `.rewrite.tmp`**, fsync=always, 26,912 acked unique
  SETs before kill observed `.rewrite.tmp`, kill + restart verified
  **0 missing / 0 bad / all acked**. Also kill + restart with no
  rewrite-in-progress observation: all acked verified.
- **Kill + restart** fsync=no, everysec, always acceptance.
- **BGREWRITEAOF** acceptance phase 1 (size shrink, post-rewrite appends,
  byte-for-byte replay, absolute expiry, expired key); in-flight +
  pending ordering covered by kill test + code ordering.
- **Trigger unchanged**; output snapshot serialization unchanged;
  `dataset_serialize` not edited. No AOF byte content change claimed.

**Why rejected:** targeted SET/INCR P=16 AOF-on scenarios **remain FAIL**;
measured no improvement vs baseline; extra correctness-sensitive complexity
not justified. No perf claim.

## 3. Revised attribution

The ~9 ms p99 is **saturation/latency-tail pressure at lower saturated
throughput**, plus specific rewrite-induced blocking in the baseline, not a
single removable ~9 ms periodic fsync. We verified removing rewrite helps;
we verified moving rewrite work off event-loop **without removing rewrite**
does not, by itself, recover T50. Further work needs **per-command
event-loop cost reduction** (or another verified hypothesis) before T50
SET/INCR P=16 AOF-on can flip; async rewrite alone is insufficient.

## 4. Checker shapes encountered (E1 only; no checker changes)

Recorded because this lane attempted a real checked-SLA implementation;
nothing below changes the checker, and nothing shipped.

1. `VEC_AS_PTR`, lengths inside `if` branches: conditional emission merge
   conflict (`PhiStateConflict`); hoist pointers/lengths. Confirmed in
   async worker.
2. `let job = raw as *T` must be paired with explicit `(*job).field`;
   pointer conversions require separate scalar copy; no field move-out.
3. Field type `*AsyncRewriteJob`, raw `ptr` conversions need explicit
   two-step `((x as ptr) as *T)`; `0 as ptr as *T` idiom.
4. `Box::into_raw(Box::new(...))` raw pointer; `Box::from_raw(raw as *T)`
   drop; no conditional field move-out.
5. `match` in `aof.sla` triggers plugin import prescan issue in this
   repo/plugin combo (`sa_std` vs `sla_std` scanning; `FileNotFound
   sa_std/vec_packed.sla`) even when `sa check` succeeds; avoided.
6. `OPTION_TAKE` alone was verified shape-compatible; `match
   Some(h).join` pattern was not needed once `go` + `sa_task_join` used.
7. `go fn(...)` requires `fn -> void`, let-initializer form, separate
   scalar handle `let h = go f(arg);`, `sa_task_join(h: u64)`; spawned
   function cannot return i32.
8. `thread::spawn(|| worker(raw))` + `JoinHandle` worked in standalone
   tests but `match` + shared-field access inside `aof.sla` was blocked;
   `go` was simpler.
9. `while` loops are not `;`-terminated; `if` blocks are.
10. SA plugin `FileNotFound vec_packed` can mask earlier checker errors;
    minimize + type-check incrementally. **Root cause here was my accidental
    misspellings `string.sla` vs `string.sa`, `status.sa`, `vec_packed.sa`,
    `user/bin`, `Slatedis`, etc. during scratch probing**, not a repo
    defect. We did not modify `sci` / plugin `sla_std` / checker.
11. SLA checked `@import` in `aof.sla` uses `sa_std/string.sa`, not
    `.sla`. 
12. No invented `@extern` atomics; final prototype relies on `sa_task_join`
    + single event-loop handoff; scratch formal atomic verification not
    claimed. Since not shipped, no stronger claim.

## 5. Recommendation (revised)

Do not merge Lane E. A future async rewrite patch needs to pair with a
verified **event-loop per-command cost reduction** or another profiled
bottleneck; async rewrite alone preserves correctness but doesn't meet
SET/INCR P=16 AOF-on T50 on this box. Keep current lane-b head `4fabcbe`.
The correctness work here is evidence, not shipped code.
