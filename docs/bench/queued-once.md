# Queued canonical arguments: one owned copy, no view crossing a suspension

Experimental step after [synchronous borrowed argv](borrowed-argv.md); not a merge decision. Includes only GET, bare SET, INCR and DECR with the appropriate arity on authorized, canonical multibulk input. Pending queue or unsuccessful single try-lock: create a fresh outer argv and one owning byte vector per argument via `view_materialize` and immediately move the standalone result into the existing FIFO. The queue holds **no** offset, pointer into the input, or field of a temporary ParseResult. A successful try-lock may use a bounded synchronous view. AOF writes use the prior path; missing AUTH, unsupported input, options, and non-view commands stay with the ordinary parser. The original lock discipline, reply order, yield cadence and durability gates remain in place. The poll sources are unchanged.

Official input SHA-256 `efaf6a8938796e399e0f3cd42bb3fd683c1e35a1afaa362626287674062d4aa0` (188,362 SA lines). Hosted, non-hybrid ASM product `f8a2f65ff77d4e1d4611b2b0a185a86d5100c2ba00e9ee30564115de19707659`; LLVM release-fast product `b40482e3fc16d3b9cd96d4249d83e4cd85eb5cab35f203a13312aa8b28097000`. Use the official two-backend build recipe from the prior step with these sources.

## Boundary and mechanism

- Both products passed binary AUTH/SET/GET, counters, forced yields, split delivery, ordered executor fallback, AOF-always, and independent default/poll single- and multi-client controls. Each also passed a true fresh-process AOF restart with exact value/list/counter/decimal and expiry outcomes.
- On **each** product, 1 / 2 / 7 requested carriers × 4 clients, 48 distinct binary values and 48 executor-prefixed pipelines per configuration; yield forced every command. A second connection read every value after the first connection was closed. This validates normal ownership and ordering in the exercised cases, not all possible schedules.
- The 64 synchronous commands retained zero argv materializations. In the explicit queued witness the noneligible leading BGREWRITEAOF command retains its ordinary 1-arg, 12-byte parse plus 1-arg, 12-byte clone; the other four commands create exactly **nine owned arguments / 69 bytes once**. No queued command borrowed. All AOF writes stayed owned. [Actual counters at the copy sites](queued-once-copy-witness.json).
- A different (instrumented, **not timed**) c50/P16 100k request run counted these three physical transfers: original RESP materialization, original queue deep-clone, and now direct creation of owned argv. Total counts old → new in two rounds were SET 550,908→253,509 / 558,357→253,560; GET 370,170→164,282 / 367,470→155,354; INCR 372,802→171,936 / 376,102→170,650. The client made setup requests contributing six additional ordinary argument copies in each arm. The workload used **zero queue re-clones** in the new binary, while synchronously borrowed requests made no argv copy. This is not total memory traffic or an allocation count. [Raw per-site observations](queued-once-contention.json).

```sh
python3 tests/borrowed_command_fixtures.py --binary "$W/asm" --work-dir "$W/fixtures"
python3 tests/queued_argv_lifetime.py --binary "$W/asm" --work-dir "$W/fixtures"
# Repeat both normal test commands with "$W/llvm".
python3 scripts/prove_borrowed_copies.py --old "$ORIGINAL_5185D8C" --trial "$PWD" \
  --out "$W/new-direct-proof" --asm "$SA_ASM" --llvm "$SA_LLVM" \
  --modules "$SA_ASM_MODULES_ARCHIVE" --queue-once
python3 scripts/observe_borrowed_contention.py --old "$W/new-direct-proof/control/diag" \
  --new "$W/new-direct-proof/candidate/diag" --bench "$REDIS_BENCHMARK" --out "$W/direct-counts"
```

## First 96-arm window, not an 80% acceptance

Use the prior stage's four-arm script and disjoint CPU masks; original parent and new candidate each use their own matched generated SA/LLVM control. All 96 arms completed with no reported error and exact postconditions. One fresh server/arm, 800 command warmup, 1M measured, c50/P16; 4 balanced crossovers, no diagnostic build or tracing. Timed client does not validate every response body. Ratios are medians of per-round ratios. Compare per command, never by averaging across modes. Poll is an unchanged implementation control; position/layout or run variability shouldn't be attributed to a poll change.

| Mode / command | Candidate ASM / candidate LLVM (range), rounds ≥80% | Candidate ASM / original ASM | Median p99 ms original ASM / candidate ASM / candidate LLVM |
|---|---|---:|---|
| Default SET | 85.2% (66.5–113.2), 3/4 | 104.0% | 4.019 / 4.251 / 3.175 |
| Default GET | 81.7% (61.1–101.0), 2/4 | 112.7% | 3.471 / 3.367 / 2.719 |
| Default INCR | 77.5% (59.1–84.0), 2/4 | 104.8% | 3.775 / 3.679 / 2.987 |
| Poll SET | 50.0% (43.4–56.6), 0/4 | 95.2% | 1.515 / 1.671 / 0.827 |
| Poll GET | 48.0% (43.4–51.8), 0/4 | 100.8% | 1.071 / 1.103 / 0.447 |
| Poll INCR | 41.5% (38.3–44.1), 0/4 | 99.2% | 1.563 / 1.567 / 0.739 |

[Every arm: RPS, p99, server CPU, load and UTC](queued-once-four-arm.csv) · [Exact product/client/driver identities](queued-once-inputs.json). All four default GET rounds were faster than original ASM, but none of SET/GET/INCR consistently exceeded 80% of its own LLVM in this short window. SET p99 was worse than original ASM. This is a validated ownership improvement on an experimental non-default branch, not a release gate pass.

## Independent, longer confirmation on the exact same binary pair

Default mode only, six alternating ASM/LLVM pairs per command; 3,000,000 requests per arm, 800 warmup, c50/P16, the same disjoint seven-server/one-client mask. No builds, tests or diagnostics during timed arms. All 36/36 client processes and final-value controls passed; each INCR arm ended at 3,000,800. This window has no original-application arm and cannot replace the separate four-arm app A/B. The native Redis server is not the denominator.

| Command | Median paired candidate ASM / same-source LLVM (range) | Rounds ≥80% | Median req/s ASM / LLVM | Median p99 ms ASM / LLVM |
|---|---:|---:|---:|---:|
| SET | 82.6% (78.5–102.0) | 5/6 | 410,297 / 473,825 | 4.199 / 3.711 |
| GET | 74.7% (64.7–87.6) | 1/6 | 445,787 / 609,164 | 3.971 / 3.095 |
| INCR | 69.8% (65.8–82.9) | 2/6 | 393,662 / 556,745 | 3.799 / 3.231 |

[All 36 longer arms with server user/system CPU, hashes and load](queued-once-confirmation.csv). SET's median clears 80%, but GET and INCR fail the stage even by median, and tails remain longer vs LLVM. Fewer copies is verified; stable 80% is not. Reproduce using SCI `scripts/compare_slaredis_hosted.py` with the same candidate ASM and LLVM binaries, `--model default --rounds 6 --requests 3000000 --server-cpus 0,1,2,3,4,5,6 --client-cpus 8` and `--command` / new output directory for each command.

## Where the remaining INCR cost was observed (earlier queue-owned-once binary)

The 6×3M paired INCR cells already show greater server user **and** system CPU on ASM than LLVM in every pair: median excess +1,383 ns user and +877 ns system per completed command. Matching command/address/byte count alone does not imply equal kernel work.

A separate diagnostic used only the two unmodified queue-owned-once binaries, INCR c50/P16, 200k/arm, four interleaved rounds. All arms used the same seven available server CPUs, the same single disjoint client CPU, no AOF, and verified post-counter 200,800. Only selected carrier count versus normal runtime selection changed. Default had nine process threads (carriers plus auxiliary threads), forced one had three. Read per-process I/O and per-thread scheduler accounting around the client run; do **not** use these short arms as the release performance gate.

| Variant | Median rps | Median p99 ms | read-like calls | write-like calls | voluntary context switches | aggregate runnable wait |
|---|---:|---:|---:|---:|---:|---:|
| One carrier, ASM | 742,690 | 2.827 | 18,689 | 25,045 | 5,224 | 0.38 ms |
| One carrier, LLVM | 1,080,436 | 1.571 | 13,601 | 25,044 | 6,017 | 0.29 ms |
| Default, ASM | 450,780 | 3.531 | 18,005 | 25,039 | 31,554 | 192.53 ms |
| Default, LLVM | 644,229 | 2.223 | 14,954 | 25,035 | 28,416 | 142.01 ms |

Server-accounted bytes were nearly equal: ~6.213 MB read, ~1.704 MB written. Paired ASM/LLVM throughput was 72.0% under one carrier and 72.1% under default. More carriers cost both backends absolute CPU/wait in this single hot-key workload; **changing the default carrier count does not explain or close the backend gap**. The ASM-to-LLVM read-like call ratio remained 1.334× (one) or 1.191× (default), while writes were ~1.000×. These are Linux process read/write-like counters, not a syscall trace, exact network packets, mutex wait, scheduler cause, or proof of smaller network payloads. Involuntary/voluntary numbers include all threads. This evidence suggests separating receive batching from execution cost in follow-up; it does not justify global scheduler or timeout changes.

[Raw 16 diagnostic arms](queued-once-carrier-io.csv) · [Exact ELF/client hashes](queued-once-carrier-io-inputs.json). Re-run on Linux with `python3 scripts/inspect_queue_accounting.py --sci "$SCI" --asm "$ASM" --llvm "$LLVM" --bench "$REDIS_BENCHMARK" --out "$W/new-io"`. This data applies to the exact queue-owned-once product, not the later queued-dispatch binary.
