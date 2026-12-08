# RESULT — slaredis performance fix (offset-view + AOF raw-bytes programme)

- Box: `85e539cd135b`, x86_64, 8 cores, 50 GiB. Date: 2026-12-08.
- Base: slaredis `378e636` (main). Work copies (mainline `/content/sa_all/` untouched, verified clean):
  - A (base): `/content/slaredis-fix/slaredis-base` — pristine copy, built as-is.
  - B (fix): `/content/slaredis-fix/slaredis-work` — copy + 3 local commits on top of `378e636`.
- Patches (apply cleanly with `git apply` in order to a pristine clone of `378e636`; verified, and the patched clone was rebuilt and re-passed the byte gate):
  - `patches/0001-range-helpers-and-parser-offset-view-foundation.patch` — `bytes.sla` range helpers, `resp.sla` `ParseResult.offs/canon/multi`, `store.sla` range probe/find/insert, `journal.sla` `journal_is_verbatim`.
  - `patches/0002-view-execution-raw-aof-poll-loop.patch` — new `src/view.sla`, `server.sla` hoisted `outbuf` + view dispatch + raw-bytes AOF.
  - `patches/0003-single-tail-hot-handlers.patch` — `commands.sla` single-tail reshape of `cmd_get`, `incr_by`, `cmd_incr`, `cmd_decr`.
- Verdict in one line: programme implemented as designed; all acceptance suites green; AOF/replies byte-identical to base on the §2 gate; clone metrics hit (conn_exec_all 11→2, view handlers 0); P=16 throughputs improve 1.23–1.39× (off) / 1.22–1.36× (AOF on), flipping some T50 scenarios — **but not all**: AOF-on write scenarios still fail T50 on this box, dominated by ~9 ms p99 stalls, and three P=16 off-AOF verdicts sit within noise of the p99 threshold. Details and every negative result below.

## 0. Setup actually used

| Item | Used |
|---|---|
| Zig | 0.17.1 x86_64-linux, `/content/tools/zig/zig` (identical md5 to `/opt/zig/zig`; PATH `/usr/local/bin/zig`) |
| SA host | `/content/sa_all/sci/zig-out/bin/sa`, built from sci `dc3d3526` (`zig build` artefact already present from an earlier same-day session; reused after verifying it builds pristine base) |
| SLA plugin (all slaredis builds) | isolated clone `/content/slaredis-fix/plugin-e2` at `45733816` + cherry-pick of `4f856a6a` (resulting commit `0f90eae7`, same subject `SEG-100`), built `libsla.so` installed into isolated HOME `/content/slaredis-fix/plhome-e2` (`.local/share/sa_plugins/installed/sla/0.1.8` + `current`). Plugin master `0e84aeff` was **not** used for slaredis (per brief §0 caveat; `fc74f61f`/`2ea87da9` confirmed ancestors of master, not of `45733816`). Checker/compiler sources untouched. |
| Build command (A and B identical) | `HOME=/content/slaredis-fix/plhome-e2 SA_PLUGIN_DEV=1 sa build-exe <repo>/src/main.sla --release-fast --no-incremental -o <repo>/src/main` (file-first argument order; flag-first is rejected by the plugin frontend parser). **Note:** `--release-fast` is this task's choice per brief — the repo itself documents only the default-optimisation `SA_PLUGIN_DEV=1 sa build-exe src/main.sla` (README:39); no `--release-fast` occurs anywhere in repo docs/scripts (grep-verified). Both A and B use it, so A/B comparison is like-for-like. |
| Loop model | `SLAREDIS_LOOP_MODEL=poll` exported for every server run (acceptance, gate, bench). Default in `main.sla` is goroutine; repo scripts do not set it. Goroutine code (`gserver.sla`) untouched — it consumes the extended `ParseResult` ignoring the new fields. |
| Redis | 7.0.15 built from source on this box earlier same day: tarball `/content/tools/redis.tar.gz` → `/content/tools/redis-7.0.15`, build `make all` in `src/` (log `/content/tools/redis-build.log`); binaries `src/{redis-server,redis-benchmark,redis-cli}`; `redis-server --version` → `Redis server v=7.0.15 sha=00000000:0 malloc=jemalloc-5.2.1 bits=64`. Not rebuilt in this session (verified in place). |
| Constraints | SAB not invoked/tested/touched; SLA checker/compiler not modified; no pushes; all work under `/content/slaredis-fix/`. |

## 1. Implementation summary

**Task A — AOF raw-bytes zero-copy.** `resp_parse` (in `src/resp.sla`) now additionally emits, for multibulk frames: `offs` ((absolute offset,len) pairs per argument, `$-1` recorded as len 0), `multi=true`, and `canon` = all `*N`/`$len` header lines end in exact CRLF (checked as `next-cend==2` from `find_line`) **and** no `$-1` seen. Inline frames leave `multi=false, canon=false`. In `conn_exec_all` the raw start (`raw_start = inoff`) is captured before `inoff` advances; for a successful write (existing condition: reply grew past `before` and `ob[before] != '-'`) with `canon && journal_is_verbatim(args)` (new helper in `journal.sla`: the 16 deterministic writes, `SET` only when exactly 3 args, `EXPIRE` excluded), the original frame bytes `[raw_start, raw_start+consumed)` of `inbuf` are staged with one `bytes_clone_range` memcpy into `aof.pending` — same pass, before compaction. All other writes keep the pre-dispatch `journal_record` re-serialisation path unchanged (SET with EX/PX → plain SET + synthesised PEXPIREAT; EXPIRE → PEXPIREAT alone; inline; LF-only headers; `$-1`). Contiguity argument verified in code: `conn_read` appends to `inbuf`; `resp_parse` returns INCOMPLETE with `inoff` unadvanced; compaction runs only after the exec pass.

**Task B — offset-view execution.** New `src/view.sla`: `view_kind` classifies by arg0's view (GET=1, SET-with-exactly-3-args=2, INCR=3, DECR=4); `view_get`, `view_set3`, `view_incrby` (+`view_incr`/`view_decr` wrappers) execute on `(&inbuf, &offs)` in single-tail shape (reply buffer taken once at entry, one return point, no by-value moves in branches; no `let vib = conns[i].inbuf` anywhere — buffer borrowed in place). Store support added in `store.sla`: `idx_probe_range`, `store_find_slot_range` (same lazy expiry/tombstone semantics), `store_insert_range` (key materialised once at insert, moved via `store_insert_at_owned`); range helpers in `bytes.sla` (`bytes_hash_range`, `bytes_eq_range_vec`, `bytes_eq_lit_ci_range`, `bytes_clone_range`). Keys/values are copied only when written into the keyspace. In `server.sla`, `outbuf` is hoisted once per exec pass (`let ob = conns[i].outbuf` at entry, threaded through all branches, written back once after the loop — including the protocol-error path). All other commands take the existing materialised path (`exec_command_move`) unchanged. AUTH gate, BGREWRITEAOF, and broken-AOF refusal precede view dispatch exactly as before.

**Task C — single-tail reshape.** `cmd_get`, `incr_by`, `cmd_incr`, `cmd_decr` in `commands.sla` reshaped to the same single-tail form (behaviour-preserving; replies verified byte-identical by acceptance + gate). `cmd_set`/`cmd_set_owned`/`exec_command_move` not reshaped (see negative results).

## 2. Clone counts (emitted `main.sa`, `EXPAND VEC_CLONE` per function)

Method: each build emits `<repo>/src/main.sa`; counted `EXPAND VEC_CLONE` occurrences inside each `@sla__<fn>(...)` region. (The file also contains `@sla__server__<fn>` module-alias duplicates with identical counts; quoted counts are the primary `@sla__<fn>` copies.)

| function | base (378e636) | fix | touched by |
|---|---:|---:|---|
| `conn_exec_all` | 11 | **2** | Task B hoist (target ≤2 ✅) |
| `view_get` | — | **0** | new |
| `view_set3` | — | **0** | new |
| `view_incrby` / `view_incr` / `view_decr` | — | **0 / 0 / 0** | new |
| `view_kind` | — | 0 | new |
| `cmd_get` | 3 | **0** | Task C |
| `incr_by` | 4 | **0** | Task C |
| `cmd_incr` / `cmd_decr` | 1 / 1 | **0 / 0** | Task C |
| `exec_command_move` | 6 | 6 | untouched (fallback dispatcher) |
| `cmd_set` / `cmd_set_owned` | 8 / 8 | 8 / 8 | untouched (fallback/replay path) |
| `resp_parse` | 0 | 0 | — |
| whole emitted file | 532 (499 fns) | 496 (527 fns) | — |

## 3. Byte-identity gate (brief §2)

Harness: `/content/slaredis-fix/harness/bytegate.py`. One 1412-byte mixed stream delivered in 7-byte fragments to a fresh server (poll, `fsync=always`): canonical multibulk writes of every verbatim type (SET/DEL/INCR/DECR/PEXPIREAT/PERSIST/HSET/HDEL/LPUSH/RPOP/SADD/SREM/ZADD/ZREM...), case variations (`get`, `set`), view-path commands, SET with EX (fallback synthesis), EXPIRE (fallback), LF-only headers (payload CRLF trailer — see note), `$-1` in SET and DEL, inline commands (CRLF and LF terminated), arity/unknown/WROTYPE/not-integer/overflow error replies, empty frames (`\r\n`, `*0`, `*-1`), a payload containing CRLF bytes, and a final LF-payload-trailer frame (protocol error + close on both).

Result (run on the work build, and re-run PASS on a pristine clone patched with `patches/`):

- Replies: **718 bytes, byte-identical** base vs fix.
- AOF: 1019 bytes both; **byte-identical after masking the two synthesised-PEXPIREAT deadlines** (each embeds its run's `now_ms`, so the raw files necessarily differ in those digit strings; masked comparison is the strongest achievable equality — both unmasked deadlines verified inside their run windows +100 s, and the explicit-input `PEXPIREAT 9999999999999` record is identical). `$-1` inputs appear in the AOF only in the base's reserialised `$0\r\n\r\n` form on both servers (fallback path), never as raw `$-1`.

Gate output (final run): `base replies: 718 fix replies: 718 identical: True / masked-identical: True / GATE PASS`.

Note discovered during gating: the parser enforces CRLF after every bulk payload (`resp.sla` payload-trailer check), so a fully LF-terminated multibulk frame is a protocol error on base and fix alike; "LF-only headers" in the canon sense means header lines LF-terminated with CRLF payload trailers, which is what the gate exercises (plus the LF-trailer error frame at the end, identical on both).

## 4. Acceptance (poll model, `tests/run_acceptance.sh <binary>`)

| suite | base | fix |
|---|---|---|
| M0 `resp_client` | 137/137, failures 0 | 137/137, failures 0 |
| listpack | 49/49, failures 0 | 49/49, failures 0 |
| AUTH nopass | 3/3, failures 0 | 3/3, failures 0 |
| AUTH with password | 13/13, failures 0 | 13/13, failures 0 |
| AOF suite (4 phases: rewrite/replay byte-equal, expiry, truncation, corrupt→69, fsync=no SIGKILL) | all pass | all pass |
| `poll_stress.py` (extra, fix only) | — | 13/13, FAILURES: 0 |

Failure-name sets: both empty; sorted `ok`-name sets of base and fix runs are **identical (209 lines, `diff` empty)**. Logs: `results/acceptance-{base,fix}.log`. The AOF phase-1 `sleep 0.4` workaround was **not** needed (no flake observed).

## 5. Bench

Driver: `/content/slaredis-fix/harness/bench.py` (raw outputs in `results/bench/raw/`, `results-block1.json`, `summary-block1.json`). Method: `redis-benchmark -c 50 -n 100000 -d 3` (LPUSH not in scope — brief §5 covers SET/GET/INCR only), scenarios SET/GET/INCR × P=1,16 × {AOF off, AOF everysec} for both sla binaries; Redis 7.0.15 (appendonly off, per `run_bench.sh` convention) once per (cmd,P) per round. **Interleaved same window**: per round the five targets run in rotated order (rotation by round index); empty dataset per invocation (Redis FLUSHALL; sla restarted, fresh AOF file when on). 1 warmup (r0, discarded) + 3 measured rounds (r1–r3). Peak RSS = server `VmHWM` sampled after each invocation (max over rounds shown). A supplementary second block (P=16 only, rounds r11–r13, same driver) was run to test verdict stability near thresholds; its raw files are the `*-r11/12/13.txt` in the same `raw/` dir and logs in `results/bench-block2.log`.

### Primary block (r1–r3 medians)

Numbers below are from re-parsing the saved raw outputs (the driver's first-pass latency regex missed the `<=` format; raw files were retained so p50/p99 are exact from redis-benchmark's latency-summary lines).

#### SET P=1
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 89847 | 105820 | 90827 | 90827 | 0.287 | 0.623 | 0.671 | 0.671 | 0.671 | 7316 | 1.000 | 1.000 | - |
| base | 98619 | 94967 | 95329 | 95329 | 0.303 | 0.831 | 0.767 | 0.903 | 0.831 | 88748 | 1.050 | 1.238 | PASS |
| fix | 102459 | 97371 | 101833 | 101833 | 0.295 | 0.791 | 0.847 | 0.735 | 0.791 | 82432 | 1.121 | 1.179 | PASS |
| base_aof | 88889 | 90253 | 87032 | 88889 | 0.471 | 1.087 | 1.119 | 1.063 | 1.087 | 87708 | 0.979 | 1.620 | PASS |
| fix_aof | 95420 | 86430 | 93809 | 93809 | 0.391 | 0.959 | 1.063 | 1.047 | 1.047 | 70648 | 1.033 | 1.560 | PASS |

#### SET P=16
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 1030928 | 1041667 | 1010101 | 1030928 | 0.615 | 1.175 | 1.207 | 1.247 | 1.207 | 7360 | 1.000 | 1.000 | - |
| base | 471698 | 414938 | 448430 | 448430 | 1.671 | 3.087 | 3.599 | 3.255 | 3.255 | 62308 | 0.435 | 2.697 | FAIL |
| fix | 555556 | 510204 | 552486 | 552486 | 1.415 | 2.351 | 2.767 | 2.543 | 2.543 | 58848 | 0.536 | 2.107 | FAIL |
| base_aof | 313480 | 306748 | 303951 | 306748 | 2.295 | 9.287 | 10.239 | 9.703 | 9.703 | 76592 | 0.298 | 8.039 | FAIL |
| fix_aof | 357143 | 425532 | 374532 | 374532 | 1.727 | 8.415 | 9.031 | 9.175 | 9.031 | 59444 | 0.363 | 7.482 | FAIL |

#### GET P=1
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 92851 | 92336 | 93721 | 92851 | 0.279 | 0.703 | 0.751 | 0.735 | 0.735 | 7328 | 1.000 | 1.000 | - |
| base | 97561 | 105597 | 105263 | 105263 | 0.279 | 0.751 | 0.911 | 0.783 | 0.783 | 88864 | 1.134 | 1.065 | PASS |
| fix | 100100 | 96993 | 92251 | 96993 | 0.287 | 0.695 | 0.879 | 0.711 | 0.711 | 84412 | 1.045 | 0.967 | PASS |
| base_aof | 104167 | 100806 | 95602 | 100806 | 0.287 | 0.735 | 0.703 | 0.871 | 0.735 | 87116 | 1.086 | 1.000 | PASS |
| fix_aof | 98912 | 102249 | 92336 | 98912 | 0.287 | 0.815 | 0.783 | 0.895 | 0.815 | 74784 | 1.065 | 1.109 | PASS |

#### GET P=16
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 1265823 | 1234568 | 1162791 | 1234568 | 0.495 | 0.999 | 1.039 | 1.023 | 1.023 | 7344 | 1.000 | 1.000 | - |
| base | 502513 | 543478 | 526316 | 526316 | 1.431 | 2.895 | 2.775 | 2.663 | 2.775 | 59196 | 0.426 | 2.713 | FAIL |
| fix | 729927 | 793651 | 699301 | 729927 | 1.063 | 2.047 | 1.895 | 2.167 | 2.047 | 46380 | 0.591 | 2.001 | FAIL |
| base_aof | 515464 | 523560 | 450450 | 515464 | 1.495 | 2.903 | 2.607 | 3.711 | 2.903 | 59684 | 0.418 | 2.838 | FAIL |
| fix_aof | 714286 | 680272 | 704225 | 704225 | 1.103 | 1.823 | 1.815 | 2.135 | 1.823 | 46660 | 0.570 | 1.782 | PASS |

#### INCR P=1
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 91912 | 98039 | 93985 | 93985 | 0.287 | 0.727 | 0.751 | 0.711 | 0.727 | 7340 | 1.000 | 1.000 | - |
| base | 90171 | 105597 | 94607 | 94607 | 0.295 | 0.951 | 0.727 | 0.839 | 0.839 | 91512 | 1.007 | 1.154 | PASS |
| fix | 94697 | 107875 | 97466 | 97466 | 0.303 | 0.991 | 0.879 | 0.879 | 0.879 | 85912 | 1.037 | 1.209 | PASS |
| base_aof | 91158 | 96246 | 80906 | 91158 | 0.431 | 1.055 | 0.999 | 1.263 | 1.055 | 85668 | 0.970 | 1.451 | PASS |
| fix_aof | 90498 | 93197 | 94607 | 93197 | 0.375 | 1.039 | 0.991 | 1.127 | 1.039 | 70632 | 0.992 | 1.429 | PASS |

#### INCR P=16
| target | rps r1 | rps r2 | rps r3 | median rps | p50 med (ms) | p99 r1 | p99 r2 | p99 r3 | p99 med | peak RSS KB | ratio vs redis | p99 ratio | T50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| redis | 1052632 | 1162791 | 1020408 | 1052632 | 0.495 | 1.535 | 1.263 | 1.239 | 1.263 | 7364 | 1.000 | 1.000 | - |
| base | 465116 | 456621 | 442478 | 456621 | 1.671 | 2.887 | 2.575 | 3.495 | 2.887 | 65452 | 0.434 | 2.286 | FAIL |
| fix | 632911 | 574713 | 571429 | 574713 | 1.343 | 2.439 | 2.663 | 2.063 | 2.439 | 55744 | 0.546 | 1.931 | PASS |
| base_aof | 327869 | 337838 | 251256 | 327869 | 2.167 | 9.711 | 9.095 | 9.999 | 9.711 | 76824 | 0.311 | 7.689 | FAIL |
| fix_aof | 438596 | 450450 | 444444 | 444444 | 1.567 | 10.055 | 8.599 | 8.423 | 8.599 | 56452 | 0.422 | 6.808 | FAIL |

### B/A ratios (medians, primary block)

| scenario | P=1 off | P=1 AOF | P=16 off | P=16 AOF |
|---|---:|---:|---:|---:|
| SET | 1.068× | 1.055× | 1.232× | 1.221× |
| GET | 0.921× | 0.981× | 1.387× | 1.366× |
| INCR | 1.030× | 1.022× | 1.259× | 1.356× |

### Supplementary block 2 (P=16, rounds r11–r13, same driver; medians)

- SET P16: redis 943396 rps (p99 1.399 ms) | base 395257 (0.419, p99×2.58, FAIL) | fix 540541 (0.573, p99×1.90, **PASS**) | base_aof 263852 (0.280, p99×7.69, FAIL) | fix_aof 384615 (0.408, p99×6.46, FAIL). B/A off 1.368×, AOF 1.458×.
- GET P16: redis 1219512 (1.031) | base 529101 (0.434, p99×2.47, FAIL) | fix 709220 (0.582, p99×1.93, **PASS**) | base_aof 515464 (0.423, p99×2.84, FAIL) | fix_aof 699301 (0.573, p99×1.87, PASS). B/A off 1.340×, AOF 1.357×.
- INCR P16: redis 1020408 (1.031) | base 469484 (0.460, p99×2.67, FAIL) | fix 628931 (0.616, p99×2.24, FAIL) | base_aof 318471 (0.312, p99×9.59, FAIL) | fix_aof 458716 (0.450, p99×8.74, FAIL). B/A off 1.340×, AOF 1.440×.

(6-round combined medians: SET-off fix ratio 0.544 / p99×2.045 FAIL; GET-off fix 0.590 / ×1.943 PASS; INCR-off fix 0.589 / ×1.898 PASS; AOF write scenarios FAIL in every cut.)

### Fallback-command check (brief §3 accepted downside)

HSET/SADD/ZADD, P=16, AOF everysec, `-n 20000 -d 3 -c 50`, 1 warmup + 3 rounds, base vs fix medians: HSET 243902 → 263158 (**+7.9%**), SADD 312500 → 338983 (**+8.5%**), ZADD 206186 → 238095 (**+15.5%**). The predicted 2–5% downside from ref overhead was **not observed** on this box — the hoisted outbuf apparently outweighs the `offs` overhead on the fallback path too. (Raw: `results/bench/raw/fb-*.txt`.)

## 6. T50 verdicts (primary block, per scenario)

| scenario | base (A) | fix (B) |
|---|---|---|
| SET P=1, AOF off | PASS | PASS |
| SET P=1, AOF everysec | PASS (p99×1.62) | PASS (p99×1.56) |
| GET P=1, AOF off | PASS | PASS |
| GET P=1, AOF everysec | PASS | PASS |
| INCR P=1, AOF off | PASS | PASS |
| INCR P=1, AOF everysec | PASS | PASS |
| SET P=16, AOF off | FAIL (0.435, p99×2.70) | **FAIL — marginal** (0.536, p99×2.107; block2 PASS at ×1.90) |
| SET P=16, AOF everysec | FAIL (0.298, p99×8.04) | FAIL (0.363, p99×7.48) |
| GET P=16, AOF off | FAIL (0.426, p99×2.71) | **FAIL — marginal** (0.591, p99×2.001; block2 ×1.93 PASS, combined-6 ×1.943 PASS) |
| GET P=16, AOF everysec | FAIL (0.418, p99×2.84) | **PASS** (0.570, p99×1.78) — flipped |
| INCR P=16, AOF off | FAIL (0.434, p99×2.29) | **PASS** (0.546, p99×1.93) — flipped (block2 p99×2.24 FAIL; combined-6 PASS) |
| INCR P=16, AOF everysec | FAIL (0.311, p99×7.69) | FAIL (0.422, p99×6.81) |

P=1 is client/latency-bound on this box (both servers beat Redis's sequential-client throughput; see negative result N1) — base already passes there in release-fast; the programme's gains are at P=16.

## 7. Negative results and honest caveats

- **N1 — P=1 shows no fix gain (and GET slightly regresses).** B/A at P=1: SET 1.068×, INCR 1.030×, GET 0.921× (AOF-on GET 0.981×). Round-to-round spread at P=1 is ±5–10% (e.g. Redis SET P=1 rounds 89847/105820/90827), so sub-10% P=1 deltas are within noise; the GET P=1 median regression (105263 → 96993) is not reproducible as a real effect across the AOF-on variant (0.981×) and is reported as noise/client-bound, consistent with the aarch64 reference ("P=1 unmoved").
- **N2 — AOF-on write scenarios at P=16 still FAIL T50, and this programme does not fix them.** SET/AOF B: 0.363× Redis, p99×7.48; INCR/AOF B: 0.422×, p99×6.81 (base: 0.298×/×8.04 and 0.311×/×7.69). Throughput improves 1.22–1.36× but p99 sits at ~9 ms in both A and B — the everysec fsync stall pattern (~1 s cadence, visible as ~10 ms p99) is untouched by clone removal/raw journaling. Anyone re-running the aarch64 reference claim ("all three flipping including with AOF") on x86 will not reproduce it for SET/INCR with AOF on.
- **N3 — Three P=16 AOF-off verdicts are within noise of the p99 threshold and flip between blocks** (SET-off fix: block1 p99×2.107 FAIL → block2 ×1.898 PASS → combined-6 ×2.045 FAIL; GET-off fix: ×2.001 FAIL → ×1.931 PASS → combined PASS; INCR-off fix: ×1.931 PASS → ×2.242 FAIL → combined PASS). Throughputs are stable (B/A 1.23–1.37×, comfortably >0.5×Redis); it is the p99≤2× leg that straddles. Reported per-block above rather than smoothed into a single verdict.
- **N4 — Untouched clone sites remain.** `exec_command_move` still 6 `VEC_CLONE`, `cmd_set`/`cmd_set_owned` still 8 each (fallback + replay/goroutine paths). The poll-path hot commands bypass them (view execution), but goroutine-model and AOF-replay execution still pay them. Whole-file total only drops 532→496 because most functions were never touched.
- **N5 — Parser still materialises `args`.** Per the approved design (extend `resp_parse`), offs are *additional*; the per-argument Vec materialisation in parse remains for all commands (including view-executed ones, whose materialised husks are dropped). A parse path that skips materialisation for the poll loop could go further but was not in the approved design.
- **N6 — Release-fast changes the baseline story.** With `--release-fast` the pristine base already passes every P=1 scenario and sits at 0.42–0.46×Redis at P=16 (vs the repo's stored stage2-poll summary's 0.08–0.20×, which was a non-release-fast binary on another host). All T50 statements above are release-fast A/B on this box; do not compare against the repo's historical numbers.
- **N7 — Peak RSS is high in absolute terms for both** (46–92 MB at these workloads vs Redis ~7.3 MB), though fix is consistently ≤ base at P=16 (e.g. GET P=16: 46.4 MB vs 59.2 MB; INCR P=16 AOF: 56.5 vs 76.8 MB). Not addressed by this programme.
- **N8 — Bench harness limitation:** the repo's `run_bench.sh` cannot interleave two sla binaries, so a custom driver (§5) was used; it reuses the same redis-benchmark parameters and T50 definitions but its server-restart cadence (restart per invocation for empty dataset) matches `run_bench.sh`'s reset semantics. Redis was run with appendonly off (repo convention); sla+AOF verdicts are therefore against a non-persistent Redis, as in the repo gate.

## 8. Files

- Patches: `/content/slaredis-fix/patches/000{1,2,3}-*.patch` (against `378e636`, verified `git apply` + rebuild + gate PASS on a pristine clone).
- Work trees: `/content/slaredis-fix/slaredis-work` (fix, 3 commits over `378e636`), `/content/slaredis-fix/slaredis-base` (pristine A).
- Harnesses: `/content/slaredis-fix/harness/{bytegate.py,bench.py}`.
- Evidence: `/content/slaredis-fix/results/` — `acceptance-{base,fix}.log`, `bench/raw/*.txt` (all 120 primary + 45 block2 + fallback invocations), `bench/results-block1.json`, `bench/summary-block1.json`, `bench-block2.log`. (Block-2 `results.json` in `results/bench/` was overwritten by the supplementary run; block-1 data preserved as `results-block1.json`/`summary-block1.json`, and all raw outputs remain.)
- Note: `/content/slaredis-fix/hark-patches/` appeared during this session from an external (aarch64 sandbox) sync; it is not part of this task's deliverables, was not used, and was left untouched.
