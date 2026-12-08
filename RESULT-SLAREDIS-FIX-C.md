# RESULT-SLAREDIS-FIX-C — Lane C: single-tail收口 (`commands.sla`)

Box 25024, base `378e636`, integrated tree = Hark B + Lane A + Lane C
(branch `slaredis-laneB`). Patch: `patches/C-01-single-tail-hot-handlers.patch`
(applies standalone to pristine `commands.sla` — verified `git apply --check` —
and cleanly on the integrated tree).

## What changed (per Hark D3/G2 shape: every branch reassigns `out`, one tail return)

- `cmd_get`: arity / nil / wrongtype / hit branches → single-tail. This is the
  empty-DB bench case: the nil branch was one of 3 branch-clones.
- `incr_by`: wrongtype / not-int / overflow / success → single-tail via a `bad`
  selector (precedence preserved: wrongtype before parse, parse before overflow
  check on the parsed value, creation at 0).
- `cmd_incr` / `cmd_decr`: wrappers single-tail'd over `incr_by`.

No behaviour change intended: same error texts, same reply bytes, same store
effects (arity checked before lookup; overflow edges identical:
`cur == INT64_MAX` for +1, `cur == INT64_MIN` for −1).

## VEC_CLONE counts (`EXPAND VEC_CLONE` in emitted `.sa`, per function)

| function | base | Hark B tree | + Lane C (final) |
|---|---:|---:|---:|
| `cmd_get` | 3 | 3 | **0** |
| `incr_by` | 4 | 4 | **0** |
| `cmd_incr` | 1 | 1 | **0** |
| `cmd_decr` | 1 | 1 | **0** |
| `cmd_set` / `cmd_set_owned` | 8 / 8 | 8 / 8 | 8 / 8 (untouched) |
| `exec_command_move` | 6 | 6 | 6 (untouched) |

Hark's G2 table predicted exactly this: branch-`return w(out,..)` = 2–3 clones,
assign-and-single-tail-return = 0. Confirmed on x86 for all four handlers.

## Verification

- Acceptance on integrated tree: M0 137/137 (includes GET miss/hit/wrongtype,
  INCR/DECR overflow and not-int cases byte-for-byte), listpack 49/49,
  AUTH 3/3+13/13, AOF suite all pass — `results/acceptance-final.log`.
- Byte gate vs base (mixed stream incl. GET-miss, INCR overflow/not-int/arity,
  WRONGTYPE): replies 718 B identical, AOF identical modulo synthesised
  deadlines (`harness/bytegate.py`).
- Bench: no regression — Lane D table (integrated B vs A): the reshaped handlers
  sit on the materialised fallback path (inline/LF frames, wrong-arity forms,
  AOF replay, goroutine driver); poll-path hot GET/INCR go through `vcmd_*`
  (already 0). P=1 GET in Lane D: B/A 0.982 (noise band, see Lane D RESULT N1).

## Unresolved

- `cmd_set`/`cmd_set_owned` (8 clones each) and `exec_command_move` (6) were
  **not** reshaped: multi-exit by necessity (option parsing loop with syntax
  errors; owned-args tuple returns). On the poll path SET goes through
  `vcmd_set` (0) for the 3-arg case; the remaining clones are paid only by
  >3-arg SET, replay, and goroutine paths. Listed here so the coordinator can
  schedule a follow-up if totals matter — whole-file count is 496 vs base 532.
