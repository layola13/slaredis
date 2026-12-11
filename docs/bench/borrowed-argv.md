# Default goroutine: bounded borrowed-argument experiment

This page records the **first**, synchronous-only stage; use its [pinned checkout](https://github.com/layola13/slaredis/tree/e22d246bb9e509a217f622f4e2d30faa367d0277) to replay the first-stage commands. The current [queue-owned-once follow-up](queued-once.md) has its own commands and counters.

This is an experimental branch, not a release or permission to merge. Parent application commit: `5185d8c923c3a42474d3b64a461487016264328c`. The poll implementation is unchanged. Only complete canonical multibulk GET, bare SET key value, INCR and DECR on an already-authorized connection are eligible. A queued predecessor disqualifies the command. The store mutex must be obtained immediately; on a miss there is no second try-lock. Existing error handling, AUTH, write-ahead journal handling and the queued executor all retain owned argv. With AOF on, GET alone can borrow; application-owned persisted keys/values and reply bytes must still be copied where required. Do **not** extend the view past unlock, hand it to the executor or AOF, or add future view commands without reviewing the non-parking, no-escape and persistent-state contracts.

## Functional witness

Two production, non-hybrid Linux releases were built from one SHA-256 input SA `6f163a5f2e15d2be3a955953a737268b0aef7f35fe62e5e8f2dbffbd75414606`. ASM ELF `bdecc956c8ceb3b21fbeac66a0e5684f84cd346a27e70490ac482f173615104d`; LLVM release-fast ELF `58bd6e6b31721b56ce301e5e767cb9bec4a7ba0ca75b1ee48389b47ce21333a6`. With a configured native SDK, installed SLA plugin, official non-LLVM and LLVM-enabled SCI drivers and the hosted ASM modules archive, run from the application checkout:

```sh
SLA_NO_FRESHNESS_CACHE=1 "$SA_LLVM" sla build src/main.sla --out "$W/app.sa"
"$SA_ASM" build-asm "$W/app.sa" --asm-driver=hosted -o "$W/asm"
"$SA_LLVM" build-exe "$W/app.sa" --release-fast -o "$W/llvm"
python3 tests/borrowed_command_fixtures.py --binary "$W/asm" --work-dir "$W/fixtures"
python3 tests/borrowed_command_fixtures.py --binary "$W/llvm" --work-dir "$W/fixtures"
```

Both products passed binary SET/GET, numeric updates, split delivery, mixed-case names, AUTH, SET PX, an ordered mixed pipeline following an executor-only command, forced yields and AOF-always. Separate preexisting hosted controls passed on **both** backends: default and poll, each at (1 requested carrier, 1 client) and (2 requested carriers, 4 clients); AOF-always restart recovered a 5,528-byte journal, exact counter 2, 5,200-byte value, two decimal scores, list order and stable absolute expiration.

## Verify actual copies, without instrumenting a timed binary

```sh
python3 scripts/prove_borrowed_copies.py --old "$CONTROL_CHECKOUT" --trial "$PWD" \
  --out "$W/new-copy-proof" --asm "$SA_ASM" --llvm "$SA_LLVM" \
  --modules "$SA_ASM_MODULES_ARCHIVE"
```

Use an empty, work-disk output location and a clean parent checkout for the control. The script copies only application source into two private build directories, links an owned, test-only atomic counter object into a **private copy** of the standard archive, checks the call in each emitted function body, and runs ordinary local traffic. It counts actual non-null bulk parameter transfers in resp_parse, actual deep clones in g_clone_args, and successful borrowed inline hits by command. It does **not** count incoming socket copies, stored value ownership transfers, response writes, all allocations or arbitrary traffic. The counters never ship in a production build. One final diagnostic request is subtracted from the owned parser delta.

| Witness | Control owned argc / bytes | Candidate owned argc / bytes | Control → candidate deep queued clones | Borrowed GET / SET / INCR / DECR |
|---|---:|---:|---|---|
| 64 synchronous commands | 144 / 1,104 | 0 / 0 | 0 → 0 | 16 / 16 / 16 / 16 |
| Ordered 5-command pending pipeline | 10 / 81 | 10 / 81 | 10 / 81 bytes → 10 / 81 bytes | 0 / 0 / 0 / 0 |
| 16 commands, AOF always | 36 / 276 | 28 / 220 | 0 → 0 | 4 / 0 / 0 / 0 |

See [machine-readable measurements](borrowed-argv-copy-witness.json). This stage establishes the lifetime boundary and copy count under these conditions, not a speedup or an 80% ASM/LLVM gate.

## Four-arm result: mixed, not a default rollout

Hosted ASM vs the LLVM release-fast binary from the **same** generated application SA for each revision. The unmodified control was the previous production product, candidate is the new product defined above. These are not comparisons against native Redis. Linux x86-64; loopback; real default goroutine on seven available cores 0–6, client 8; poll server core 1 and client core 2. No manual carrier override, password or AOF during timing, c50 / P16, 800 warmup then 1,000,000 completed commands per fresh server and arm. Each cell uses four balanced four-arm rounds (Williams order). No tracing or instrumentation during timing. 96/96 arms completed; all finite request/reply controls and postconditions passed with no reported client/server error. The off-the-shelf timed client does not independently validate each returned payload. All post-INCR counters were exactly 1,000,800; SET/GET retained the expected value. This short window had substantial default-mode run spread.

| Mode | Command | Candidate ASM / candidate LLVM, within-round median (range) | Rounds ≥80% | Candidate ASM / parent ASM | p99 ms, parent ASM / candidate ASM / candidate LLVM |
|---|---|---:|---:|---:|---|
| Default | SET | 78.9% (67.6–81.7) | 2/4 | 109.9% | 3.539 / 3.483 / 3.019 |
| Default | GET | 78.5% (58.8–82.8) | 2/4 | 92.4% | 3.039 / 3.623 / 2.471 |
| Default | INCR | 85.3% (75.7–99.1) | 2/4 | 107.4% | 4.039 / 3.795 / 3.059 |
| Poll, code unchanged | SET | 46.6% (39.5–50.3) | 0/4 | 100.2% | 1.659 / 1.535 / 0.879 |
| Poll, code unchanged | GET | 52.4% (41.9–68.4) | 0/4 | 102.7% | 1.911 / 1.395 / 0.611 |
| Poll, code unchanged | INCR | 54.9% (45.2–58.6) | 0/4 | 101.3% | 1.759 / 1.531 / 0.903 |

Percentages use the median of paired ratios, not ratios of independent medians; p99 columns are per-arm medians. [Raw per-arm RPS, p99, load, server user/system CPU, order and exact UTC](borrowed-argv-four-arm.csv); [executable/client/driver hashes](borrowed-argv-timing-inputs.json). Do not attribute fluctuation in untouched poll code to a new algorithm. Candidate default GET regressed vs previous ASM on throughput and tail; INCR's median clears 80%, but only two rounds did. **No stable 80%, no merge recommendation, no parity claim.**

The timing driver imports the pinned SCI [ordinary loopback benchmark helper](https://github.com/layola13/sci/blob/570dcc599b692b2c9ce4087879bf08ae6cfb8c17/scripts/compare_slaredis_hosted.py). It refuses overlapping/unavailable CPU masks; pass different disjoint masks explicitly if needed.

```sh
python3 scripts/compare_borrowed_commands.py --sci "$SCI" --bench "$REDIS_BENCHMARK" \
  --old-asm "$PARENT_ASM" --old-llvm "$PARENT_LLVM" \
  --new-asm "$W/asm" --new-llvm "$W/llvm" --out "$W/new-timing"
python3 scripts/observe_borrowed_contention.py --old "$W/new-copy-proof/control/diag" \
  --new "$W/new-copy-proof/candidate/diag" --bench "$REDIS_BENCHMARK" --out "$W/new-coverage"
```

Separate from timing: two ordinary diagnostic runs/command, each c50/P16/100,000 in the default model. Of 100,000 requested commands, only 15,376–17,072 SET, 18,889–22,104 GET and 15,729–16,873 INCR actually borrowed inline. Six extra owned arguments per run came from client setup commands and are separately reported, not counted as benchmark traffic. The remaining command parameters were both materialized and deep-cloned for the queue. These bounds describe the instrumented run, not a sample from the scored binaries. [Measured copy counts and queued bytes](borrowed-argv-contention.json). Next experiment: give eligible queued commands **fresh owned arguments once**; never pass a view into the queue or infer lifetimes from performance.
