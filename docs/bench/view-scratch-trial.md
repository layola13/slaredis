# Reused ViewParse offsets: mechanism confirmed, server rollout rejected

The poll trial reused one private record only inside its synchronous exec pass. In the default model the record belonged to an unshared prefix function which never parks. It returned before the original caller could yield, run owned fallback, or wait for AOF/executor work. Each parse cleared visible state/valid length; only success published offsets. Queued arguments stayed owned. No alternate server configuration or unsupported short-circuit was substituted.

Against actual application functions from each backend, a positive fixture alternated ordinary GET, empty-value SET, eight/nine-argument MGET (including normal fallback), and valid fragmented input. Across 1,888 parser calls, stock ASM made 3,520 128-byte and 1,888 153-byte calloc calls; stock LLVM had exactly the same numbers via malloc. Trial ASM and LLVM each made **one of each**. These are counts for the diagnostic caller reusing one record throughout; the live server creates a record per run/pass, not one process-wide. Complete reply ordering, normal AUTH, four clients with 1/2/7 carriers and forced yields, AOF-always and fresh AOF restart on both server modes/backend products passed. [Products and witnesses](view-scratch-inputs.json).

|Model|Command|Stock ASM / stock LLVM|Trial ASM / trial LLVM|Trial / stock ASM (wins)|p99 stock ASM → trial ASM / trial LLVM, ms|
|---|---|---:|---:|---:|---|
|default|SET|98.4%|74.7%|90.2% (0/4)|4.727 → 5.307 / 4.079|
|default|GET|74.9%|84.4%|99.9% (2/4)|3.567 → 3.855 / 3.923|
|default|INCR|82.8%|81.6%|93.7% (2/4)|4.395 → 5.555 / 3.923|
|poll|SET|48.5%|56.3%|105.9% (4/4)|1.615 → 1.511 / 0.891|
|poll|GET|46.8%|55.0%|96.0% (1/4)|1.295 → 1.215 / 0.679|
|poll|INCR|49.9%|46.2%|98.6% (1/4)|1.691 → 1.699 / 0.907|

[96 fresh balanced arms](view-scratch-four-arm.csv), 800 warm-up, N=1M, c50/P16, localhost, same original normal controls, masks, exact postconditions and balanced [four-arm runner](../../scripts/compare_borrowed_commands.py) as the [previous experiment](shared-copy-trial.md). Ratios are per-pair medians; wins compare the four trial ASM rates directly to their respective stock ASM rates. **Decision: not promoted.** Default SET/INCR lost throughput and worsened p99. Some ratio gains came from slower same-source LLVM, not faster ASM. Poll remains below 60% on all three commands; this is not stable 80%.
