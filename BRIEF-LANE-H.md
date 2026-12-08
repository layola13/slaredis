# BRIEF — Lane H: per-command event-loop cost attribution (analysis only)

From: coordinator (muse), 2026-12-08. Worker: Seaglass (oc, 25024).
Base: lane-b 4fabcbe. Build: E2 plugin combo, poll loop model,
--release-fast --no-incremental. Scratch tree: slaredis-laneH.
Shipped trees are read-only for this lane; no SAB.

## Why this lane

Lane E closed with a revised attribution: the P=16 AOF-on p99 tail is
saturation tail pressure at a lower saturated throughput, compounded by
rewrite blocking — not one removable periodic fsync. Removing rewrite
helped; making it async did not. The open variable is per-command
event-loop cost: it sets the saturation point. Quantify it before anyone
writes the next optimisation.

## Question

At P=16 saturation, where does per-command time go? Break the poll-loop
command path into stages and price each one, for SET, GET, INCR, in both
AOF-off and AOF-on (appendfsync=everysec) modes:

1. read syscall + buffer management
2. RESP parse (including any clone/copy of argument bytes)
3. dispatch (command lookup, arity/shape checks)
4. store operation (hash probe, entry access, value write)
5. reply encode + write syscall
6. AOF append (capture, buffer, write; rewrite cost reported separately)
7. loop overhead (poll wait excluded; count only work-side overhead)

## Method requirements

- Instrumentation counters in the scratch tree, or a sampling profiler,
  or both; state which stages are measured directly and which are
  derived by subtraction.
- Same bench harness as the earlier lanes (repo scripts with the
  Lane G p99 parser fix). Same-window interleaved runs against lane-b
  unmodified as the control; at least 3 measured rounds after warmup.
- Preserve ALL raw artifacts (bench outputs, counter dumps, scripts)
  under results/laneH/ — Lane E lost points for quoting bench numbers
  without separately preserved raw files; do not repeat that.
- Report medians and the spread; if a stage cannot be separated with
  the available tooling, say so plainly and give a bound instead.

## Deliverable: RESULT-SLAREDIS-FIX-H.md

- Stage cost table: microseconds per op and percentage share, per
  command, per AOF mode; the saturation throughput each mode reaches.
- Tail attribution: at saturation, which stages dominate the p99 tail
  and why (queueing vs service time), stated as a claim with evidence.
- Top-3 per-command cost reduction candidates: for each, the stage it
  attacks, the expected gain (with the arithmetic shown), the risk, and
  which known scheme it corresponds to (command-scoped arena, flat
  write buffer, offset-view parsing extension, slim entry, or new).
- One concrete recommendation for the next implementation lane:
  exactly what to change, in which files, and the predicted effect on
  the P=16 AOF-on SET/INCR T50 verdicts under everysec-vs-everysec.
- Honest negatives are full credit. A stage priced at zero with
  evidence beats a guessed ranking.
