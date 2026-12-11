# Shared forward-copy candidate: not promoted

No changes to the Redis app or the published compiler here. A native SA standard-library experiment selected a bulk move only when it agrees with the existing forward byte loop: destination at/below source, or above it by at least the count. Otherwise the reference loop remained. Zero length and both existing nonzero null-check paths were retained. The same G3 application SA was byte-identical for every arm.

| Model | Command | Stock ASM / stock LLVM | Trial ASM / trial LLVM | Trial / stock ASM (wins) | p99 stock ASM → trial ASM / trial LLVM, ms |
|---|---|---:|---:|---:|---|
| default | SET | 71.7% | 87.5% | 101.9% (3/4) | 3.567 → 3.915 / 3.231 |
| default | GET | 76.5% | 70.3% | 101.0% (2/4) | 3.687 → 4.007 / 2.655 |
| default | INCR | 75.6% | 83.9% | 100.7% (2/4) | 3.783 → 3.243 / 3.399 |
| poll | SET | 49.3% | 47.2% | 98.2% (1/4) | 2.083 → 2.131 / 0.979 |
| poll | GET | 47.7% | 49.7% | 108.3% (3/4) | 1.255 → 1.495 / 0.475 |
| poll | INCR | 42.8% | 39.1% | 105.7% (3/4) | 1.631 → 1.415 / 0.623 |

Separate same-window paired ratios, not ratios of aggregate medians; masks, user/system CPU, loads and order in [all 96 arms](shared-copy-four-arm.csv). Four balanced rounds, per arm 800 warm-up then one million normal c50/P16 commands on localhost. Ratios between backends are also sensitive to changes on the LLVM side; mixed throughput and worse GET p99 rule out promotion. No 80% conclusion. [Exact products, input and normal witnesses](shared-copy-inputs.json).

The [prior default sample](segment-transfer-trial.md) was terminated with the long-running application; its gprofng experiment header reports it was not cleanly closed. Interpret the retained sampled times and instruction-verified PC mappings only as hypothesis selection, not a census of server CPU. Two separate 10M poll sampling attempts retained only 95/76 clock samples; they are not sufficient for a causal ranking and are excluded. This does not change the previous complete timed windows or byte-count witnesses.

Replay each normal four-arm window with [the checked runner](../../scripts/compare_borrowed_commands.py), `--models poll` then `--models default`, `--commands GET INCR SET --requests 1000000`, providing stock and private candidate release binaries via the four labelled options. A remote checkout of this evidence-only branch contains no rejected trial implementation.
