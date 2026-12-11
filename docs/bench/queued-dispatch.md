# Narrow dispatch for already-owned queued commands

Experimental stage on top of [queue-owned-once](queued-once.md); no new borrowing or queue format. In the default goroutine executor, the store lock and generic rewrite/journal gates remain in their original places. When AOF is disabled and owned argv has an exact eligible shape, dispatch by first ASCII byte, length, exact case-insensitive verb and arity, directly to the **same** existing cmd_set/get/incr/decr. Generic fallbacks and AOF-enabled operation call the original dispatcher. The original generic INCR dispatch checked seven preceding names under the same mutex. This change does not modify SET/GET/INCR implementations, parse rules, poll, mutex scope or timeouts.

Both hosted backends were built from SHA-256 SA `af95487ab246aad2638818f9a23b321b40460d3f69c494361a959f77bde5438f`; new ASM `0a2825a5af3934143587236c15398328dccae4deebb083da65dcfe5b5840f43b`, new LLVM `55e0804bc46103124e72b8ff56c193cbe9b04da976598f6e7f61acb7c2cad79f`. The real linked ASM contains the call from g_exec_batch between the same lock/unlock, and the helper contains the four original targets plus the generic fallback. Both products passed:
- nominal AUTH/queue ordering, split binary input and AOF-always tests;
- 1/2/7 carriers × 4 clients, 48 ordered executor-prefixed pipelines and 48 saved values per configuration with yield=1;
- mixed-case valid commands, DEL/ECHO/list/SET PX generic paths, signed counters, ordinary nonnumeric/wrong-type Redis responses, AOF off and always;
- full fresh-process AOF restart with 5,528-byte journal, correct expiry, list, scores, value and counter.

Re-run `tests/borrowed_command_fixtures.py`, `tests/queued_argv_lifetime.py`, and `tests/queued_dispatch_semantics.py` with `--binary "$BIN" --work-dir "$W/fixtures"` on each real binary. Use the [previous build/timing method](borrowed-argv.md). The four-arm control for this experiment is the **immediately preceding queue-owned-once code** (not original main). Each backend comparison uses its own revision's identical compiler input. No instrumented binaries were timed.

| Default model | New ASM / preceding ASM, wins | New ASM / new LLVM (paired range), rounds ≥80% | Median p99 ms preceding ASM / new ASM / new LLVM |
|---|---:|---:|---|
| SET | 115.6%, 4/4 | 80.7% (76.9–85.2), 3/4 | 3.911 / 3.335 / 2.987 |
| GET | 101.2%, 2/4 | 80.2% (78.2–91.6), 3/4 | 3.851 / 3.727 / 3.771 |
| INCR | 109.5%, 3/4 | 74.5% (65.4–87.0), 1/4 | 3.567 / 3.319 / 2.851 |

[48 original arms](queued-dispatch-arms.csv) · [Exact hashes and arm order](queued-dispatch-inputs.json). Fresh servers, 800 warmup + 1M measured per arm, c50/P16, server CPUs 0–6 and client CPU 8, default carriers, four balanced complete rounds per command. All client/server exit and exact postcondition checks passed, not a payload audit of each timed request. A prior interrupted window produced only ten complete arms and was **excluded entirely** before rerunning the same four-arm protocol. Absolute GET throughput was much less decisive than SET; the paired baseline is important. The stronger previous 3M confirmation belongs only to the earlier product. These results justify saving the candidate for further testing, **not** declaring stable 80%, native parity, or a merge.

## Longer paired confirmation on the current exact product

Six alternating rounds per command, the default goroutine server on CPUs 0–6 and client on CPU 8, c50/P16, 800 warmup and 3,000,000 timed requests per fresh process. Each of 36 client runs and final controls passed (3,000,800 after each INCR); no sampling, build or diagnostic overlapped the timed window. This is the new application against its own same-source LLVM, not the original application or native Redis.

| Command | Paired ASM / LLVM median (range) | Rounds ≥80% | Median req/s ASM / LLVM | Median p99 ms ASM / LLVM |
|---|---:|---:|---:|---:|
| SET | 79.5% (71.8–100.1) | 3/6 | 422,716 / 544,990 | 3.579 / 3.503 |
| GET | 85.0% (68.7–95.7) | 4/6 | 476,536 / 554,869 | 3.199 / 3.091 |
| INCR | 80.1% (76.4–93.1) | 3/6 | 432,921 / 538,374 | 3.735 / 3.471 |

[Raw results from every longer arm](queued-dispatch-confirmation.csv). A point median at or slightly over 80% is not stable if several pairs still miss; consider tails independently. Do not mix ratios between the different short and long windows or declare overall parity. Re-run using the previous stage's six-pair recipe with these new exact executables.
