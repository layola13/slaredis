# RESULT-SLAREDIS-FIX-A — Lane A: AOF raw-bytes

Box 25024 (`85e539cd135b`, x86_64, 8 cores). Base slaredis `378e636`. Builds:
E2 plugin (`45733816`+`4f856a6a` cherry-pick, isolated HOME `plhome-e2`),
`SA_PLUGIN_DEV=1 sa build-exe src/main.sla --release-fast --no-incremental`,
`SLAREDIS_LOOP_MODEL=poll`. Step-0 heads verified (slaredis/sci/plugin match brief;
sala is `d860972`, one commit past the brief table's `dbe8547` — docs-only, unused).

## What Lane A found in the Hark integration

Hark's B patches (0001+0002) already implement D1 raw-span journaling **only for
view-path writes** (`view_journal_record` in `src/view.sla`, invoked for
SET-3/INCR/DECR executed on views). Every other verbatim write (DEL, HSET, LPUSH,
…) takes the materialised path and re-serialises via `journal_record` — byte-identical
for canonical frames, but no raw-copy saving. Lane A's spec coverage set is the full
16-name verbatim family, so Lane A extends raw coverage to the materialised path:

## Lane A patch (`patches/A-01-raw-bytes-verbatim-coverage.patch`, on top of B-01+B-02)

- `src/journal.sla` (Lane A domain): new `journal_is_verbatim(args)` — the 16
  deterministic writes of `journal_is_write` minus EXPIRE, with SET verbatim only
  when exactly 3 args (SET with EX/PX options and EXPIRE keep the synthesised
  PEXPIREAT path, unchanged).
- `src/server.sla` `conn_exec_all` (wiring point, same place Hark's own journal
  hook lives): when a multibulk frame is materialised (non-view path), if
  `view_parse` reports `canon` (all header lines exact CRLF, no `$-1`) and
  `journal_is_verbatim(args)`, the raw span `[vstart, vstart+consumed)` is staged
  via one `view_copy` memcpy instead of building `rec_pre`. Inline frames never
  set it (`canon` false by construction). Success condition unchanged
  (reply grew and first byte != `-`). Applied after dispatch, before compaction;
  `inbuf` is not mutated by dispatch, so the span is still live.

Fallbacks (unchanged classic path): SET with >3 args, EXPIRE, inline commands,
LF-only header lines, any `$-1` bulk. Note (verified empirically): bulk payload
trailers must be CRLF for the parser at all — an LF payload trailer is a protocol
error on base too; "LF-only headers" therefore means header lines LF-terminated
with CRLF payload trailers, which `canon` correctly excludes from raw.

## Verification (on the integrated tree: Hark B + Lane A + Lane C)

- Hark's own byte test `tests/hark_aof_bytes.py` (7-byte fragments): AOF files
  base vs integrated **byte-identical, 429 B**; replies identical.
- Independent mixed-stream gate (`harness/bytegate.py`, 1412 B stream: canonical
  writes of all verbatim types, lowercase variants, SET EX, EXPIRE, LF-headers,
  `$-1` SET/DEL, inline CRLF/LF, arity/unknown/WRONGTYPE/not-int/overflow errors,
  empty frames, CRLF-containing payload, LF-trailer protocol-error frame):
  replies **718 B byte-identical**; AOF 1019 B both, identical after masking the
  two synthesised-PEXPIREAT deadlines (each embeds its run's `now_ms`; both
  verified inside run windows). `$-1` appears in output AOF only as reserialised
  `$0\r\n\r\n` on both servers.
- Acceptance (poll): 137/49/3/13 + AOF suite all pass on integrated tree
  (`results/acceptance-final.log`); base run likewise all-pass with identical
  ok-name set (209 lines).
- Clone counts: `journal_is_verbatim` 0; `conn_exec_all` unchanged at 2.

## Unresolved / notes

- Raw coverage is now complete for the spec's verbatim set, but note the saving
  for materialised commands is one memcpy vs `journal_record` re-serialisation;
  measured end-to-end effect is inside the Lane D table (HSET/SADD/ZADD P=1
  B/A with AOF: 0.994 / 0.998 / 0.987 — i.e. no measurable gain or loss there;
  Hark's ARM run showed −2…−5% for those without Lane A).
- `sala` head mismatch vs brief table (see header) — docs repo only, no build impact.
