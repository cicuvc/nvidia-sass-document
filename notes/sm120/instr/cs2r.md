# CS2R — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`CS2R` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x805`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Special-register read on the integer pipe:** `CS2R[.32] Rd, SRa` → `Rd = SRa`, the
fixed-latency counterpart of the decoupled `mio_pipe` `S2R`.  The instruction is
`INST_TYPE_COUPLED_MATH` with `VIRTUAL_QUEUE = None` and its write scoreboard pinned (`*7`), so
it neither claims nor needs one.

- **64-bit is the default**: `Rd:Rd+1 = SRa:SRa+1` (both even-aligned).  `.32` reads a single
  32-bit special register.
- `SRa` is an 8-bit index at [79:72]; `SRZ` = 255 is the zero constant, so `CS2R Rd, SRZ`
  materialises a zeroed 64-bit pair in one instruction.
- Idioms: `clock64()` → `CS2R Rd, SR_CLOCKLO`, `clock()` → `CS2R.32 Rd, SR_CLOCKLO`,
  `%globaltimer` → `CS2R Rd, SR_GLOBALTIMERLO`
  ([`sm90/instr/cs2r.md`](../../sm90/instr/cs2r.md) § Semantics (verified)).

The dumped sm_120 encoding is the same single CLASS `0x805` as sm_90, with a 1-bit `sz`/`ftz`
field at [80] (64 = 1 default, 32 = 0) and `IDEST_SIZE = 32 + ((sz==64)*32)` (this note's
*Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `CS2R {R4,R5}, SRZ` clears both nonzero words.
  Explicit `.64` has the same effect. The `.32` form leaves the neighbouring word intact.
  Complementary predicates preserve the original bits on inactive lanes. The assembler
  rejects an odd pair base with `MISALIGNED_REG_ERROR`
  ([128-thread probe](../../../tests/asm_construct/test_cs2r.py)).
- **H100 (GH100, sm_90)** — the fact that does apply: `CS2R` is assigned to `int_pipe`, so a
  `CS2R; burst; CS2R` window cannot measure ALU admission — it observes service drain, which is
  why the corrected depth probes timestamp a counted `BAR.SYNC` from another subcore instead
  ([`sm90/arch/h100_fixed_admission_depth.md`](../../sm90/arch/h100_fixed_admission_depth.md) § Corrected counted-barrier construction).
- **RTX 5090 (GB202, sm_120)** — on the GB202 part `CS2R SR_CLOCKLO` windows are the timing
  primitive for the fixed-pipe probes: the FP64 burst probe brackets predicated-off `@P6` bursts
  with `CS2R` reads ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Cross-check: LSU and XU admission on GB202 (same burst method)).
- **RTX 5090** — that use has a known limit: NCU replay perturbs the in-kernel `CS2R` spans, so
  all credit depths are taken from unprofiled runs and NCU is used only for counter classification
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § NCU cross-check).
- **RTX 5090** — the [four-warp BF16 comparison](../../../experiments/sm120_schedule/bf16-zero-pairs-results.md)
  clears 128 accumulator words per lane with 64 pair reads. None claims a write
  scoreboard. Some carry requests for older users of the destination registers.
- **RTX 5090 (GB202, sm_120)** — clearing 128 independent words between two clock
  reads took 65 clocks for 64 pair reads and 139 clocks for 128 single-word reads.
  The empty window took one clock. These are scheduled burst spans, with no
  dependent consumer in the window ([single-warp timing](../../../experiments/sm120_schedule/bf16-zero-pairs-results.md),
  [probe](../../../experiments/sm120_schedule/check_zero_clocks.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/cs2r.md`](../../sm90/instr/cs2r.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Verified encodings (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`bar_defer_blocking_zh.md`](../bar_defer_blocking_zh.md) | mentions `CS2R` 17× |
| architecture note | [`mem_scbd_zh.md`](../mem_scbd_zh.md) | mentions `CS2R` 15× |
| architecture note | [`sm100/instr/utchmma.md`](../../sm100/instr/utchmma.md) | mentions `CS2R` 10× |
| decoder | [`tools/decode_cs2r.py`](../../../tools/decode_cs2r.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_cs2r.py`](../../../tests/asm_construct/test_cs2r.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_b2r_interlock.py`](../../../tests/asm_construct/probe_b2r_interlock.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `cs2r_` | `0x805` | `/QInteger("64"):sz :Rd SpecialRegister:SRa` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32 + ((sz==`QInteger@"64"))*32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32 + ((sz==`QInteger@"64"))*32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`cs2r_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `sz` |
| [23:16] | `Rd` | 8 | `Rd` |
| [79:72] | `imm8` | 8 | `SRa` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `cs2r_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `cs2r_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `cs2r_` | `OOR_REG_ERROR` | Register is out of range |
| `cs2r_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `cs2r_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
