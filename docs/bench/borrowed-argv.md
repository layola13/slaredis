# Default goroutine: bounded borrowed-argument experiment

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
