# RESULT-SLAREDIS-FIX-D — Lane D: acceptance + bench, final T50 table

Box 25024 (`85e539cd135b`, x86_64, 8 cores, 50 GiB). A = pristine slaredis
`378e636`; B = integrated fix (Hark D2 patches B-01..B-03 + Lane A-01 + Lane C-01).
All builds E2 plugin + `--release-fast --no-incremental`;
`SLAREDIS_LOOP_MODEL=poll` everywhere. Redis 7.0.15 built from source on this box
(`/content/tools/redis-7.0.15/src`, `make all`; not on PATH by default — bench runs
prepend that dir to PATH).

## Step-0 verification (this lane, repeated at integration)

`hostname=85e539cd135b`, 8 cores; heads: slaredis `378e636` ✓, sci `dc3d3526` ✓,
sa_plugin_sla `0e84aeff` ✓; **sala = `d860972`, not the brief table's `dbe8547`**
(`dbe8547` is its parent — docs-only repo, not used by any lane's build; flagged,
not silently accepted). Zig 0.17.1 present. `/content/slaredis-fix/hark-patches/`
present with 0001–0003 + RESULT (filenames slightly longer than the brief's
shorthand, content as expected). E2 combo built on sci `dc3d3526` without needing
the `65eded2c` fallback.

## Acceptance (poll, integrated B; log `results/acceptance-final.log`)

`SLAREDIS_LOOP_MODEL=poll sh tests/run_acceptance.sh <B>`: M0 **137/137**,
listpack **49/49**, AUTH **3/3 + 13/13**, AOF suite **all phases pass** →
`ACCEPTANCE ALL PASS`. Base A run identically all-pass; sorted ok-name sets
identical (209 lines, diff empty). No failures to name. The AOF phase-1
sleep workaround was not needed on this box.

## Bench method

`scripts/bench/run_bench_ab.sh` (from Hark patch B-01) with Lane D fixes
(`patches/D-01-bench-ab-parse-raw-rss.patch`, `D-02-bench-ab-parse-header.patch`):
per round order redis → A → B → A+AOF → B+AOF, 1 warmup + 3 measured rounds,
medians, `-c 50 -n 100000 -d 3` (lpush `-n 10000`), empty dataset per invocation,
T50 = throughput ≥50% of Redis **and** p99 ≤2× Redis, per scenario.
Script defects found and fixed in Lane D's domain (scripts/bench):
1. inherited `parse_raw` misread redis-benchmark 7.0.15 latency rows
   (`50.000% <= …` format) — now parses the latency-summary line;
2. no RSS recorded — now appends per-invocation `VmHWM` to `rss.csv`.
First bench pass with a still-broken p99 parse (header row matched) was discarded
whole (kept as `results/bench-ab-final-run1-brokenparse/`) and rerun clean;
numbers below are the rerun (`results/bench-ab-final/`, raw per invocation
in `raw/`, RSS in `rss.csv`). Note the same parse bug is inherited in the repo's
`run_bench.sh` — historical repo summary p99 columns should be treated with care.

## Total table (medians; raw rounds + peak RSS for the six T50 scenarios below)

Script summary (rerun):

| scenario | redis ops/s | A ops/s | B ops/s | B/A | A/redis | B/redis | redis p99 | A p99 | B p99 | A+AOF ops/s | B+AOF ops/s | B/A (AOF) | A+AOF p99 | B+AOF p99 | T50 A | T50 B | T50 A+AOF | T50 B+AOF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|
| set P=1 | 95419.85 | 96805.42 | 102040.81 | 1.054 | 1.015 | 1.069 | 0.767 | 0.919 | 0.767 | 86355.79 | 95602.30 | 1.107 | 1.127 | 0.983 | PASS | PASS | PASS | PASS |
| get P=1 | 94517.96 | 100908.17 | 99108.03 | 0.982 | 1.068 | 1.049 | 0.719 | 0.847 | 0.775 | 94428.70 | 95419.85 | 1.010 | 0.831 | 0.831 | PASS | PASS | PASS | PASS |
| incr P=1 | 90415.91 | 94428.70 | 99206.34 | 1.051 | 1.044 | 1.097 | 0.767 | 0.839 | 0.767 | 89766.61 | 96246.39 | 1.072 | 1.079 | 0.871 | PASS | PASS | PASS | PASS |
| hset P=1 | 88417.33 | 92165.90 | 95328.88 | 1.034 | 1.042 | 1.078 | 0.743 | 1.071 | 0.991 | 81037.28 | 80580.17 | 0.994 | 1.207 | 1.199 | PASS | PASS | PASS | PASS |
| lpush P=1 | 95238.10 | 91743.12 | 86956.52 | 0.948 | 0.963 | 0.913 | 0.799 | 1.071 | 1.191 | 89285.71 | 84033.61 | 0.941 | 1.151 | 1.231 | PASS | PASS | PASS | PASS |
| sadd P=1 | 92421.44 | 104931.80 | 100200.40 | 0.955 | 1.135 | 1.084 | 0.823 | 0.855 | 0.903 | 81967.21 | 81766.15 | 0.998 | 1.231 | 1.303 | PASS | PASS | PASS | PASS |
| zadd P=1 | 91407.68 | 92165.90 | 91575.09 | 0.994 | 1.008 | 1.002 | 0.823 | 0.983 | 1.007 | 75471.70 | 74515.65 | 0.987 | 1.247 | 1.255 | PASS | PASS | PASS | PASS |
| set P=16 | 1030927.81 | 485436.91 | 628930.81 | 1.296 | 0.471 | 0.610 | 1.183 | 2.983 | 2.199 | 315457.41 | 469483.56 | 1.488 | 9.151 | 8.839 | FAIL | PASS | FAIL | FAIL |
| get P=16 | 1204819.38 | 537634.38 | 900900.88 | 1.676 | 0.446 | 0.748 | 1.047 | 2.791 | 1.623 | 497512.44 | 826446.31 | 1.661 | 2.839 | 1.607 | FAIL | PASS | FAIL | PASS |
| incr P=16 | 1111111.12 | 476190.50 | 684931.50 | 1.438 | 0.429 | 0.616 | 1.191 | 2.759 | 2.071 | 337837.84 | 526315.81 | 1.558 | 8.511 | 8.167 | FAIL | PASS | FAIL | FAIL |

Raw rounds (rps r1/r2/r3, p99 ms r1/r2/r3) and peak RSS (KB, max over rounds
incl. warmup sampling in `rss.csv`):

- SET P=16: redis [1123596,1030928,970874] p99[1.015,1.183,1.383] RSS 6420;
  A [485437,454545,505050] p99[3.015,2.983,2.751] RSS 62240;
  B [689655,628931,584795] p99[2.015,2.199,2.391] RSS 43252;
  A+AOF [313480,317460,315457] p99[9.575,9.151,8.767] RSS 76768;
  B+AOF [487805,406504,469484] p99[8.839,9.903,7.575] RSS 43624.
- GET P=16: redis [1162791,1204819,1333333] p99[1.047,1.159,0.959] RSS 6404;
  A [480769,540541,537634] p99[2.951,2.527,2.791] RSS 59320;
  B [884956,900901,934579] p99[1.631,1.623,1.527] RSS 37044;
  A+AOF [518135,487805,497512] p99[2.927,2.839,2.711] RSS 59548;
  B+AOF [826446,1136364,787402] p99[1.831,1.263,1.607] RSS 37272.
- INCR P=16: redis [1111111,840336,1111111] p99[1.159,1.191,1.215] RSS 6408;
  A [476190,456621,520833] p99[2.759,2.687,2.919] RSS 65436;
  B [694444,684932,684932] p99[2.127,2.071,2.007] RSS 46192;
  A+AOF [355872,332226,337838] p99[9.455,8.511,8.175] RSS 76836;
  B+AOF [515464,531915,526316] p99[8.167,6.999,9.367] RSS 46884.
- SET P=1: redis med 95420 RSS 6264; A [92507,97087,96805] RSS 85544;
  B [102459,98912,102041] RSS 73520; A+AOF RSS 86396; B+AOF RSS 57564.
- GET P=1: redis med 94518 RSS 6364; A [100908,101215,97561] RSS 86060;
  B [100301,99108,96712] RSS 70652; A+AOF RSS 87784; B+AOF RSS 72840.
- INCR P=1: redis med 90416 RSS 6364; A [94429,101112,93284] RSS 91140;
  B [101833,94518,99206] RSS 75220; A+AOF RSS 86532; B+AOF RSS 62532.
- Peak RSS for the remaining P=1 tests (KB): hset A 101560 / B 104152 /
  A+AOF 112452 / B+AOF 101160; lpush 18508 / 18684 / 18828 / 17980;
  sadd 91088 / 94368 / 95184 / 83948; zadd 107572 / 108748 / 119448 / 105700;
  redis ≈6.4 MB throughout.

## T50 verdicts (final, per scenario) — which pass, which don't, why

**PASS after fix (flipped from FAIL):**
- SET P=16 AOF-off: A FAIL (0.471×, p99×2.52) → **B PASS** (0.610×, p99×1.86).
- GET P=16 AOF-off: A FAIL (0.446×, ×2.67) → **B PASS** (0.748×, ×1.55).
- GET P=16 AOF-on: A FAIL (0.412×, ×2.71) → **B PASS** (0.686×, ×1.53).
- INCR P=16 AOF-off: A FAIL (0.429×, ×2.32) → **B PASS** (0.616×, ×1.74).

**Still FAIL after fix:**
- SET P=16 AOF-on: B 0.455×, p99 8.839 ms (×7.47). Throughput also <0.5.
- INCR P=16 AOF-on: B 0.474×, p99 8.167 ms (×6.86). Throughput also <0.5.
  Cause: ~9 ms p99 stalls in *both* A and B under `everysec` — the fsync cadence
  stalls the single-threaded loop; clone removal/raw journaling (B/A 1.49×/1.56×
  on throughput) does not touch fsync stall latency. This is the same failure the
  independent first implementation measured (`RESULT-SLAREDIS-FIX.md` §7-N2),
  reproduced with Hark's B + Lane A/C: **on x86 the AOF-on write scenarios do not
  flip**, unlike Hark's ARM box.

**PASS before and after (no regression, no claim):** all seven P=1 scenarios
(both AOF modes). On this 8-core box P=1 is not client-bound the way Hark's
2-core ARM box was, but A already exceeds Redis throughput at P=1 in
release-fast (ratios 0.86–1.14), and B/A there is 0.93–1.11 — noise band.
Hark's P=1 conclusions were not carried over; these are fresh x86 measurements.

**B/A at P=16:** SET 1.296× (AOF 1.488×), GET 1.676× (1.661×), INCR 1.438×
(1.558×) — same direction as Hark's ARM ratios (1.56/1.79/1.64), somewhat
smaller on x86; peak RSS drops ~30–38% at P=16 (e.g. GET 37.0 MB vs 59.3 MB).

## Cross-check against the earlier independent implementation

Before the lane restructure, the same programme was implemented independently
(`patches/0001-0003`, `RESULT-SLAREDIS-FIX.md`) and benched with a rotating-order
driver: P=16 B/A 1.23–1.39×, AOF-write scenarios still FAIL, P=1 unmoved.
Conclusions agree; Hark's B (separate view parser — hot commands skip `resp_parse`
materialisation entirely) is faster at GET P=16 (900901 vs 729927 median ops/s).
The lane-integrated numbers above supersede for this brief.

## Unresolved

- AOF-on write T50 at P=16 needs fsync-stall work (group-commit/async fsync or
  p99 accounting under everysec) — outside D1+D2 scope, not attempted.
- Inherited `parse_raw` bug also exists in repo `run_bench.sh`; fixing it there
  is a one-line follow-up for the coordinator (Lane D domain, not done to avoid
  diverging from the repo script in this task).
- sala head mismatch (Step 0) stands as reported.
