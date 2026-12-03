# PMTRIG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`PMTRIG` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fe_pipe`; opcode(s) `0x801`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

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

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/pmtrig.md`](../../sm90/instr/pmtrig.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90 == sm_120, CUDA 12.8) — Evidence `sm90+sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | fixed scalar admission depths and the mixed-leaf matrix |
| architecture note | [`sm100/instr/pmtrig.md`](../../sm100/instr/pmtrig.md) | mentions `PMTRIG` 2× |
| architecture note | [`sm103/instr/pmtrig.md`](../../sm103/instr/pmtrig.md) | mentions `PMTRIG` 2× |
| architecture note | [`sm107/instr/pmtrig.md`](../../sm107/instr/pmtrig.md) | mentions `PMTRIG` 2× |
| decoder | [`tools/decode_pmtrig.py`](../../../tools/decode_pmtrig.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_pmtrig.py`](../../../tests/asm_construct/test_pmtrig.py) | exercises the instruction (presence only) |
| test / probe | [`tests/pmtrig_test.cu`](../../../tests/pmtrig_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `pmtrig_` | `0x801` | `[!]:Pp *:imm` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `16` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`pmtrig_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [47:32] | `Sb` | 16 | `imm` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `pmtrig_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fe_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm90+sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
