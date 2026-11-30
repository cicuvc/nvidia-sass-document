# SGXT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SGXT` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x21a`, `0x81a`, `0x1c1a`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Sign/zero-extend from a bit position:** take the low `N` bits of `Ra` and extend them to
32 bits — `S32` sign-extends (the default; `fmt` [73] = 1), `.U32` zero-extends (`fmt` [73] =
0).  `N` is the third operand (`Rb` register, 32-bit immediate, or `URb`) and is **not**
masked.  `cw` [75] selects `.C` clamp (default, `cw` = 0: `N >= 32` returns `Ra` unchanged)
or `.W` wrap (`cw` = 1: `N mod 32`); `N = 0` gives 0.  `Rd`/`Ra`/`Rb` may not be R254.

This is the SASS lowering of PTX `szext.{clamp,wrap}.{s32,u32}`; ptxas uses the `SHF` idiom
instead when the width is a compile-time constant in plain C
([`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § Semantics, § Cross-comparison).

The dumped sm120 form has 3 CLASS — `sgxt__RRR_RRR` `0x21a`, `sgxt__RuIR_RIR` `0x81a`,
`sgxt__RUR_RUR` `0x1c1a` — and the sm_90 const-bank shapes `0xa1a` (RCR) / `0x1a1a` (RCxR)
are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a 16-case battery confirms the semantics: sign and zero
  extension for N=1..31, `N=0 -> 0`, clamp `N=32`/`33`/`0xFFFFFFFF -> Ra` unchanged, wrap
  `N=32 -> 0`, `N=33 -> 1`, `0xFFFFFFFF -> 31`, plus `Ra=0x80000000` at N=1 and `Ra=0x8` at
  N=4; both the register (`RRR`) and uniform (`RUR`) width operands work
  ([`test_sgxt.py`](../../../tests/asm_construct/test_sgxt.py),
  [`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § SM120 verification).
- **RTX 5090** — the assembler reproduces the ptxas sm_120 `szext` encodings bit for bit:
  `SGXT[.W][.U32] R7, R4, 0x5` against the four `REF` vectors, mode bits `cw` at [75] and
  `fmt` at [73] being the only difference
  ([`test_sgxt.py`](../../../tests/asm_construct/test_sgxt.py),
  [`tools/decode_sgxt.py`](../../../tools/decode_sgxt.py)).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `SGXT` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — ALU-Heavy producer: gap 2 to an ALU-Heavy consumer (`IADD3`), 3 fine / 4 safe
  coarse to an ALU-Lite consumer, gap 2 to an FMA-Lite consumer
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured**: the const-bank shapes, which the sm_120 dump does not carry anyway; their
  text form was never exercised even on sm_90
  ([`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a1a`, `0xa1a`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/sgxt.md`](../../sm90/instr/sgxt.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified PTX→SASS), § Verified encodings (sm_90, CUDA 13.1 — via `szext` inline asm) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `SGXT` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `SGXT` 3× |
| architecture note | [`sm100/instr/sgxt.md`](../../sm100/instr/sgxt.md) | mentions `SGXT` 2× |
| decoder | [`tools/decode_sgxt.py`](../../../tools/decode_sgxt.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_sgxt.py`](../../../tests/asm_construct/test_sgxt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `sgxt__RRR_RRR` | `0x21a` | `/CWMode("C"):cw /FMT("S32"):fmt :Rd :Ra :Rb` |
| `sgxt__RUR_RUR` | `0x1c1a` | `/CWMode("C"):cw /FMT("S32"):fmt :Rd :Ra :URb` |
| `sgxt__RuIR_RIR` | `0x81a` | `/CWMode("C"):cw /FMT("S32"):fmt :Rd :Ra *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@SGXT_Imm`, ``SIDL_NAMES@SGXT_Rb`, ``SIDL_NAMES@SGXT_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`sgxt__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [75:75] | `sz` | 1 | `cw` |
| [73:73] | `sz` | 1 | `fmt` |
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
| `sgxt__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sgxt__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sgxt__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `sgxt__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `sgxt__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sgxt__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sgxt__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sgxt__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `sgxt__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sgxt__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `sgxt__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `sgxt__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `sgxt__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `sgxt__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
