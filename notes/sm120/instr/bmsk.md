# BMSK — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`BMSK` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x21b`, `0x81b`, `0x1c1b`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Bitmask from position and width:** `Rd = ((1 << width) - 1) << pos`, truncated to 32 bits, where **`Ra`
is the start position and `Rb` the width** — silicon-confirmed as pos = 4, width = 3 → `0x70`, not the other
way round ([`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md) § Semantics).

`cw` bit [75] selects clamp (`.C`, the default) or wrap (`.W`):

- **`.C`** — operands used as-is; the "clamp" is only the natural 32-bit truncation of the shifted mask, not
  a width clamp: `pos` = 2 with `width` = 32 gives `0xFFFFFFFC`, not `0x3FFFFFFC`.  `pos >= 32` → 0, and
  `width >= 32` → all bits below the position (`pos` = 0, `width` = 32 → `0xFFFFFFFF`).
- **`.W`** — `pos & 31` and `width & 31` first, then the same formula (`width` = 32 → 0).  Bits shifted
  past bit 31 are dropped, not wrapped to the low end.

The sm_120 dump keeps 3 CLASS — `bmsk__RRR_RRR` (`0x21b`), `bmsk__RuIR_RIR` (`0x81b`) and `bmsk__RUR_RUR`
(`0x1c1b`) — and drops the sm_90 constant-bank shapes `RCR` (`0xa1b`) / `RCxR` (`0x1a1b`).  The op is the
PTX `bfi` mask pattern `(1 << width) - 1` shifted by the position.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the formula, the C/W divergence at `width >= 32` (C keeps all bits, W uses
  `width & 31`) and at `pos >= 32` (C → 0, W wraps to `pos & 31`) were verified by a 14-case battery plus a
  three-concurrent-block `RUR` case, all against the assembler rather than ptxas
  ([`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md) § SM120 verification
  (`tests/asm_construct/test_bmsk.py`, RTX 5090)).
- **RTX 5090** — ptxas does not emit `BMSK` from plain C on sm_120: `(1u << n) - 1` lowers to `SHF.L` +
  `LOP3`, which is why the op is exercised directly (same section of
  [`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md)).
- **RTX 5090** — `BMSK` is an ALU-Heavy producer with gap 2 into an ALU-Heavy consumer and 3 fine / 4 safe
  into both an ALU-Lite and an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — a 128-operation `BMSK` stream increments only `aluheavy`, which resolved the earlier
  apparent PRMT/BMSK Heavy/Lite split as an NCU launch-ID pairing error; the ALU-Heavy leaf it shares runs
  about 0.5 inst/clock ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Static spec
  family versus measured leaf; [`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar
  family admission).
- **RTX 5090** — the encodings are also pinned offline by the repo's decoder
  ([`../../../tools/decode_bitops.py`](../../../tools/decode_bitops.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a1b`, `0xa1b`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/bmsk.md`](../../sm90/instr/bmsk.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `BMSK` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `BMSK` 3× |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `BMSK` 3× |
| decoder | [`tools/decode_bitops.py`](../../../tools/decode_bitops.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_bmsk.py`](../../../tests/asm_construct/test_bmsk.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ubmsk.py`](../../../tests/asm_construct/test_ubmsk.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `bmsk__RRR_RRR` | `0x21b` | `/CWMode("C"):cw :Rd :Ra :Rb` |
| `bmsk__RUR_RUR` | `0x1c1b` | `/CWMode("C"):cw :Rd :Ra :URb` |
| `bmsk__RuIR_RIR` | `0x81b` | `/CWMode("C"):cw :Rd :Ra *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@BMSK_Imm`, ``SIDL_NAMES@BMSK_Rb`, ``SIDL_NAMES@BMSK_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`bmsk__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [75:75] | `sz` | 1 | `cw` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `bmsk__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `bmsk__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `bmsk__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `bmsk__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `bmsk__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `bmsk__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `bmsk__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `bmsk__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `bmsk__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `bmsk__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `bmsk__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `bmsk__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `bmsk__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `bmsk__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
