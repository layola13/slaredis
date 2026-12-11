# Whole records in existing capacity: correctness pass, rollout rejected

A simple string, signed integer or binary bulk response was written directly only if the complete encoded record fit in the existing byte-vector capacity. The fast path did not reserve, resize, free, or allocate; the public length was advanced once, after all bytes had been written. Checks used subtraction before addition. On a capacity miss the original per-byte writer, allocation errors, and partial construction order were retained. AUTH, AOF, socket flush, batching and lock handling were not changed. This is a private trial, not delivered product code.

A preceding byte-only rewrite was deliberately **not timed**. Inspection of the original emitted SA and x86 showed that the frontend already generates a capacity guard and an in-place fast arm for a typed push. The generic call is the slow arm on **both** backends. Rewriting the same check would not demonstrate elimination of calls; in fact all four LLVM objects of that redundant experiment were byte-identical to stock.

The actual whole-record change above is different: on each new release backend, 318 direct eligible cases matched independently constructed bytes and sentinel boundaries; 498 capacity misses did nothing to the data, length, capacity or backing pointer. The normal public writers matched for 816 cases per backend, including preexisting prefixes, adjacent capacities, empty and binary payloads and both limits of signed 64-bit integers. Both new servers passed ordinary pipelined/forced-yield semantics, AOF and fresh restarts. [Products, direct evidence and ordinary tests](reply-room-inputs.json).

|Model|Command|Stock ASM / stock LLVM|Trial ASM / trial LLVM|Trial / stock ASM (wins)|p99 stock ASM → trial ASM / trial LLVM, ms|
|---|---|---:|---:|---:|---|
|default|SET|79.5%|67.8%|98.5% (2/4)|5.515 → 4.311 / 2.663|
|default|GET|64.1%|70.9%|108.5% (2/4)|4.451 → 3.511 / 2.843|
|default|INCR|84.7%|77.2%|94.9% (1/4)|4.851 → 4.515 / 4.379|
|poll|SET|46.0%|52.2%|97.5% (2/4)|1.611 → 1.795 / 1.027|
|poll|GET|67.4%|58.3%|95.6% (1/4)|1.263 → 1.331 / 0.639|
|poll|INCR|49.7%|51.6%|97.2% (1/4)|1.771 → 1.659 / 0.795|

[96 raw balanced arms](reply-room-four-arm.csv), [same four-arm runner](../../scripts/compare_borrowed_commands.py), 800 warm-up then 1M c50/P16 per arm on the usual disjoint masks with exact postconditions. The ratios are paired medians, not ratios of the printed tails. No combined performance claim: only default GET improved materially; poll throughput lost on each of the three commands. No promotion or 80% credit.
