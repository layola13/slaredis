# RESULT-SLAREDIS-FIX-G — Lane G: repo bench p99 reader fix

Patch: `patches/G-01-run-bench-parse-raw-p99.patch` (on lane-b `4fabcbe`;
format-patch, clean `git am` verified). Scope: `scripts/bench/run_bench.sh`
only; no server-code change.

## Finding (confirmed in Lane D, reproduced here on lane-b script)

The repo's `parse_raw` (run_bench.sh:155) cannot read redis-benchmark
7.0.15 output:

```awk
/Latency by percentile distribution:/ { lat = 1; next }
lat && NF >= 6 && $1 ~ /^[0-9.]+$/ { p50 = $3; p99 = $5; lat = 0 }
```

But redis-benchmark 7.0.15 emits a **latency-summary table**, not a
`Latency by percentile distribution:` table; and its percentile rows, if
any, read `99.000% <= X milliseconds (cumulative count N)`, not `p99`
fields in columns 3/5. Observed per-scenario output shape on this box
(7.0.15 `Summary:` block):
```
Summary:
  throughput summary: 93545.37 requests per second
  latency summary (msec):
          avg       min       p50       p95       p99       max
        0.349     0.064     0.311     0.615     0.847     1.975
```
i.e. lowercase `latency summary (msec):`; header row `avg min p50 p95
p99 max`; first data row numeric; **p50 = field 3, p99 = field 5** of the
data row. The inherited reader matched nothing → p50/p99 empty or, in
mixed outputs, read the `0.000% <= ...` minimum; verdicts built on
garbage. `median3`, `verdict`, `ratio`, `run_group` unaffected.

## Fix

```awk
/throughput summary:/ { rps = $3 }
/latency summary \(msec\):/ { lat = 1; next }
lat && NF == 6 && $1 ~ /^[0-9]/ { p50 = $3; p99 = $5; lat = 0 }
END { print rps, p50, p99 }
```
- trigger lowercase `latency summary (msec):`, escaped parens;
- `NF == 6`, numeric `$1`, matching data row after the `avg…max` header;
- `$1 ~ /^[0-9]/` (not `/^[0-9.]+$/` which would match nothing here);
- removed dead `/^Throughput summary:/ { }`.
Same correction already shipped for `run_bench_ab.sh` in round 1
(D-01/D-02); this patch applies it to repo `run_bench.sh`. Leading
comment `/^Throughput summary:/` simplified; output triple
`"rps p50 p99"` contract unchanged; `median3`/`verdict` thresholds
(throughput ratio ≥0.5, p99 ratio ≤2) unchanged.

## Verification

- `sh -n` syntax ok.
- `awk` extraction on real saved redis-benchmark 7.0.15 output
  (`set/get/incr/hset…` raws): `rps p50 p99` correctly recovered
  (example `redis-set-p1-r1`: `89365.51 0.287 0.791`, matching
  redis-benchmark's own summary `p50 .287 p99 .791`).
- Nothing else in script touched; no bench re-run required for a pure
  parse fix, but Lane D's `run_bench_ab.sh` runs (which used the
  corrected reader) provide end-to-end p50/p99 evidence.

## Unresolved

- **Historical p99 numbers in repo summaries (`scripts/bench/results/*`
  `summary.md`, `docs/`) were produced by the broken reader**; they
  should be re-derived from any retained `raw/*.txt` with this reader or
  re-measured, not cited as p99. Medians-of-p99 tables in Lane D /
  `RESULT-SLAREDIS-FIX.md` printed by hand from raw outputs are
  unaffected. First verified p50/p99 tables on this box: Lane D
  `results/bench-ab-final/summary.md`.
- redis-benchmark 7.0.15 on this box also prints `WARNING: Could not
  fetch server CONFIG` (harmless; it queries CONFIG which slaredis does
  not implement; Redis doesn't print it) — not a parse failure.
