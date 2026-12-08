# RESULT-SLAREDIS-FIX-B — Lane B: offset-view execution (Hark D2 integration)

Box 25024 (`85e539cd135b`, x86_64). Base `378e636`.

## Integration procedure (as specified)

Fresh copy of pristine `378e636` → `git am` Hark patches in order:
`0001-D2-offset-view…`, `0002-D2-remove-per-command…`, `0003-probes…`
from `/content/slaredis-fix/hark-patches/` — applied cleanly, no conflicts.
Delivered as `patches/B-01-D2-offset-view-execution.patch`,
`B-02-D2-hoist-outbuf-single-tail.patch`, `B-03-probes-D3-repros.patch`
(format-patch form, Hark authorship preserved; sequential `git am` on a pristine
clone re-verified at the end, tree identical to the integrated branch).

Build: E2 plugin combo (`45733816` + cherry-pick `4f856a6a` → `0f90eae7`,
isolated HOME `plhome-e2`, `libsla.so` 39 MB installed), sci `dc3d3526` host
(built fine with the E2 combo — the §1 fallback to sci `65eded2c` was **not**
needed), `SA_PLUGIN_DEV=1 sa build-exe src/main.sla --release-fast
--no-incremental`, `SLAREDIS_LOOP_MODEL=poll` for all runs.

## Key shapes — verified in source and in emitted code

- No `let vib = conns[i].inbuf`-style whole-buffer binding anywhere in
  `view.sla`/`conn_exec_all` (grep-verified; the one remaining field move-out,
  `let ib = conns[i].inbuf` in `conn_read` at `server.sla:168`, is pre-existing
  per-read-chunk code outside the exec path and untouched by Hark).
  `inbuf` is borrowed in place (`&conns[i].inbuf`); refs are `(off,len)` u64 pairs.
- `outbuf` taken once per exec pass (`let pob = conns[i].outbuf` at
  `conn_exec_all` entry, threaded as local, written back once after the loop).
- View commands (`vcmd_get`, `vcmd_set`, `vcmd_incr_by` via `view_exec`) are
  single-tail: every branch reassigns `out`, one `return out`.
- Coverage: GET, 3-arg SET, INCR, DECR on views (B1 probe via
  `idx_probe_view`/`store_find_slot_view`; copy only when writing the keyspace);
  all other commands materialise (`view_materialize`) and run the unchanged
  classic path. AUTH-unauthed and broken-AOF frames are forced off the fast path.

## VEC_CLONE counts (emitted `.sa`, `EXPAND VEC_CLONE` per function, x86 build)

| function | base 378e636 | Hark B (this box) |
|---|---:|---:|
| `conn_exec_all` | 11 | **2** (spec ≤2 ✅) |
| `vcmd_get` | — | **0** |
| `vcmd_set` | — | **0** |
| `vcmd_incr_by` | — | **0** |
| `view_parse` / `view_materialize` / `view_journal_record` | — | 0 / 0 / 0 |
| `cmd_get` (materialised path; Lane C's file) | 3 | 3 (unchanged here) |
| whole file | 532 (499 fns) | 514 (535 fns) before Lane A/C |

(Hark's ARM build quoted conn_exec_all 12→2; x86 base is 11 — same fix, count
differs by one site between toolchains. Hark's first-cut 0.81× negative result
is recorded in his RESULT §D2 and was not reproduced here — we integrated his
second cut directly.)

## Acceptance on the Hark-B tree

Poll mode: M0 137/137, listpack 49/49, AUTH 3/3 + 13/13, AOF suite all pass
(run on the final integrated tree incl. Lane A/C: `results/acceptance-final.log`;
Hark-B-only build also passed the byte gate — see Lane A RESULT).
Byte gate vs base: replies identical, AOF identical (429 B Hark test;
718 B-reply / 1019 B-AOF masked mixed-stream gate).

## Unresolved

- `cmd_get`/`incr_by` on the materialised path still carry their branch clones
  in the Hark-B tree (3/4) — that is Lane C's domain, closed by C-01 in the
  integrated tree (both 0 after C).
- Goroutine model untouched and untested here (upstream panic on Hark's ARM box
  is pre-existing per his E8; out of scope).
