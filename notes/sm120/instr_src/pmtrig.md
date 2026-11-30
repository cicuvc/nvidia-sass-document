## Semantics

**Performance-monitor trigger.**  `PMTRIG [!]Pp, <16-bit mask>` fires a programmatic event:
the immediate is a bitmask with one bit per programmatic event, combined on the SM's
performance-monitor hardware with hardware events through host-programmed Boolean functions
to increment one of the four PM counters.  `Pp` gates the trigger (default `PT`, hidden in
disassembly), `Pg` is the ordinary guard, and nothing in SASS reads the counters back.

Single CLASS `pmtrig_`, opcode `0x801`, `fe_pipe`, `INST_TYPE_COUPLED_MATH`.  It has no
register operands (`ISRC_B_SIZE = 16`, immediate only), so no `TABLE_TRUE`/`TABLE_OUTPUT`/
`TABLE_ANTI` row applies and nothing is waited on.  `pm_pred`[103:102] (`PMN` default,
`PM1`/`PM2`/`PM3`) is a shared per-instruction tag on every sm_120 class, not a PMTRIG
field.  ptxas lowers `pmevent N` to `1 << N` and passes `pmevent.mask` through; a
*predicated* `pmevent` becomes a branch with an unconditional trigger, so the `Pp` slot is
reachable only from hand-written SASS.

## Measured behaviour

- **RTX 5090 / GB202 (sm_120) and sm_90** — the encoding is identical on both archs (CUDA
  12.8): `pmevent 0` = `PMTRIG 0x1`, `pmevent 15` = `PMTRIG 0x8000`, `pmevent.mask 0x5` =
  `PMTRIG 0x5`, and the assembler round-trip reproduces the lo64 for every vector
  ([`sm90/instr/pmtrig.md`](../../sm90/instr/pmtrig.md) § Verified encodings; decoder
  [`decode_pmtrig.py`](../../../tools/decode_pmtrig.py)).
- **RTX 5090** — a six-variant kernel (plain, `P1`/`!P1`, `@!P0`) runs without fault on the
  sm_120 part, and `ncu` counts 12 instructions for a kernel with four `pmevent`s against 8
  without them (delta = 4 PMTRIGs), with no per-opcode PMTRIG counter existing
  ([`sm90/instr/pmtrig.md`](../../sm90/instr/pmtrig.md) § Capturing the events, probe
  [`test_pmtrig.py`](../../../tests/asm_construct/test_pmtrig.py)).
- **RTX 5090** — the counters are inert without a profiling session: `CS2R {R0,R1}, SR_PM0`
  is legal but returns 0, and hand-tagging PMTRIGs `?PM1`/`?PM2`/`?PM3` changed no readable
  counter under `ncu` (root), where `SR_PM0` instead mirrors the live per-SMSP instruction
  counter with the CS2R reads excluded ([`sm90/instr/pmtrig.md`](../../sm90/instr/pmtrig.md)).
- **RTX 5090** — no user-reachable capture path: the CUPTI Event API is unsupported on
  compute capability 7.5 and higher, and `ncu --query-metrics` lists 5189 profiling plus 824
  pm-sampling metrics with zero `pm0..pm15`/`pmevent`/`PMTRIG` entries ([pmtrig.md](../../sm90/instr/pmtrig.md)).
