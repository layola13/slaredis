# RESULT-SLAREDIS-FIX-F — Lane F: edge clones

Patch: `patches/F-01-single-tail-cmd-set.patch` (on lane-b `4fabcbe`;
format-patch, clean `git am` verified). Source tree `slaredis-laneF`
(branch `lane-b-laneF`). Scope: `src/commands.sla` only.

## VEC_CLONE per function (emitted `.sa`, lane-b vs Lane F)

| function | lane-b 4fabcbe | Lane F | shape verdict |
|---|---:|---:|---|
| `cmd_set` | 8 | **0** | multi-exit + by-value `out`, but rewritable: single `o`, `bad` flag + `break`, keyspace only when `bad==false`, one tail return. |
| `cmd_set_owned` | 8 | **0** | same + `(args, o)` tuple return; error branches assign `o`, `args` not conditionally moved on error; success-only `args.remove(1/2)` are in-place `Vec::remove`, not field move-out; single tail `(args,o)`. |
| `exec_command_move` | 6 | 6 (unchanged) | **Not safely reducible in application code.** SET / HSET / SADD / fallback return `(args,out)` tuples in *mutually exclusive conditional branches*; conditional moves of `args` trigger clones or checker rejection (Hark D3 G1/G3 + G2 "assign-and-single-tail-return" only covers `Vec`, not whole-arg tuple relocation). Requires compiler `take`/`replace`, which this task forbids. |
| whole emitted file | 496 | **464** | |
| `conn_exec_all`, `cmd_get`, `incr_by`, `vcmd_*` | 2,0,0,0 | 2,0,0,0 | unaffected |

## Semantics — zero behaviour change claimed only after verification

- Acceptance (poll): M0 137/137, listpack 49/49, AUTH 3/3 + 13/13, AOF
  all-pass; **failure-name sets empty; sorted ok-name set identical to
  lane-b (209 lines)** — `results/acceptance-laneF.log`.
- Byte gate (`harness/bytegate.py`, lane-b vs Lane F): replies + AOF
  identical (synthesised-timestamp masking only, as in round 1).
- Targeted SET variants vs lane-b, identical replies: `EX`, `PX`, bare
  missing value after option, non-numeric value, unknown option,
  `EX 0`, `EX 1 PX 2`, plain overwrite, `EX` overwrite, `PX` overwrite,
  arity, case. AOF `EX`/`PX` records (plain SET + synthesised PEXPIREAT
  vs verbatim) unaffected.
- Ordering inside `cmd_set`/`cmd_set_owned` preserved: validation happens
  on borrows before any keyspace mutation; on syntax/value error
  **nothing** has been written (`bad` short-circuit; keyspace block
  skipped); `deadline`, option scan order (EX/PX mutually exclusive,
  `deadline != 0`, overflow clamp, `ms/sec > 0`, `i64::MAX/1000`),
  `hash`, `store_find_slot`, `entry_reset`, `store_insert*`, `sval`,
  `expire_ms`, reply bytes all unchanged; `args` returned on every path;
  `args` untouched on error returns; `args.remove(1)` after `args.remove(2)`
  order preserved in success.

## Bench check (no regress), lane-b vs Lane F, P16 + P1, AOF on, medians-4

- SET P=1 F/B ~1.037 (noise; canonical SET3 on poll routes through
  `vcmd_set`, not `cmd_set_owned`; SET P=1 canonical in repo harness
  likewise).
- SET P=16 F/B ~0.986 (noise; routes through `vcmd_set`; auto-rewrite
  noise dominates; removing rewrite in Lane E scratch shrinks it).
- INCR P=16 F/B ~0.947 (noise; disjoint handler; AOF rewrite
  dominance; nothing in Lane F touches it).
- Because poll canonical hot paths bypass both reshaped handlers, Lane F
  is a **clone-count win** (and insurance for materialised / replay /
  error paths), not a P16 bench lever. No measured regression; noise
  band not claimed as gain.
- The materialised-path commands that *would* reach `cmd_set_owned`:
  SET with EX/PX, inline SET (non-multibulk), LF-only frames, `$-1`
  frames, SET arity/syntax errors. Their clone counts reduced; bench
  not run on Redis-vs scaling for those separately; acceptance +
  byte-identity cover correctness.

## Unresolved

- `exec_command_move` 6 clones blocked on compiler `take`/`replace`
  (E1, not in scope). 
- Pre-existing `cmd_hset_owned` / `cmd_sadd_owned` (already 0 in
  lane-b, per Lane B counts) unaffected.
