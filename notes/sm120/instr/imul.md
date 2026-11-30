# IMUL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IMUL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x224`, `0x225`, `0x824`, `0x825`, `0x1c24`, `0x1c25`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer multiply without an addend:** `IMUL` is the multiply-only member of the shared IMAD opcode family — the sm_120 dump declares all
six of its CLASSes `*(ALT)*` and gives them IMAD's own opcodes, with the addend slot fixed to RZ (`*255` in the class's `Rc` field), so
`IMUL Rd, Ra, Rb` is the `IMAD Rd, Ra, Rb, RZ` decode ([`sm90/instr/imad.md`](../../sm90/instr/imad.md) § Pseudo (IMUL degeneration)).

- **LO** — `Rd = low32(Ra × Rb)`, `IDEST_SIZE` 32.
- **WIDE** — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Rb)` with `Pu` = carry; `Rd` must be even-aligned (`MISALIGNED_REG_ERROR`).

`fmt` (bit [73]) selects U32/S32 and the dump's default is `S32`; `.U32` is the spelling the latency probes use.  The sm_120 dump has
6 CLASS — `imul__RRR` (`0x224`), `imul__RUR` (`0x1c24`), `imul__RsIR` (`0x824`) and their `_wide_` twins (`0x225`, `0x1c25`, `0x825`) —
i.e. register, uniform-register-multiplier and immediate-multiplier shapes in LO and WIDE.  Compared with the sm_90 dump's 10 CLASS
([`sm90/instr/imul.md`](../../sm90/instr/imul.md) § Variants) the constant-bank shapes `RCR` (`0xa24`) and `RCxR` (`0x1a24`) plus their
wide twins are gone; there is no HI mode and no `.X` overlay for IMUL, and no immediate-addend shape.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMUL` is an FMA-Heavy operation despite the dump's `fmalighter_pipe` label: one 128-operation stream
  moves `smsp__inst_executed_pipe_fmaheavy_subpipe_fmaheavy` by exactly 128 in the exhaustive mnemonic scan, and `IMUL` is one of the
  three named representatives of the about-12-credit FMA-Heavy admission window
  ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Heavy subpipe;
  [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — result forwarding for `IMUL.U32 Rd, Ra, Rb` (the probe's producer): final value at gap 2 for ALU Lite, FMA Lite and FMA
  Heavy, 3 fine / 4 coarse for ALU Heavy.  At gap 2 the ALU-Heavy consumer reads `Ra` itself (`2` in that run) rather than the product,
  while the architectural result is `0x3f800000` ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit result).
- **RTX 5090** — the FMA-Heavy leaf is shared with IMAD/IDP but `IMUL` does not add a second cost: IMAD.LO measures 2.077
  clocks/instruction and IMAD.HI/IMAD.WIDE 4.074, so LO-form multiply service is one beat per instruction
  ([`../subcore_compute_conflict.md`](../subcore_compute_conflict.md) § extended probe).
- **H100 (sm_90)** — the same class of rate on the sm_90 part: IMAD/IMUL 2.01 clocks/instruction, IMAD.WIDE/IMAD.HI 4.01
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).
- **Not measured**: no IMUL arithmetic battery exists, so the RZ-addend reading, the `.U32`/`S32` difference and the WIDE `Pu` are dump
  facts — the `Pu` matrix was measured for `IMAD.WIDE`, `IMAD.HI` and `IMUL32I.WIDE` only
  ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § `Pu` predicate output).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `IMUL.LO` (`7 * -6 = 0xffffffd6`, wrapping low-32 product; only `.LO` exists in the sm_120 dump) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a24`, `0x1a25`, `0xa24`, `0xa25`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/imul.md`](../../sm90/instr/imul.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `IMUL` 6× |
| architecture note | [`fmaheavy_latency.md`](../fmaheavy_latency.md) | mentions `IMUL` 3× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `IMUL` 3× |
| test / probe | [`tests/asm_construct/probe_fmaheavy_latency.py`](../../../tests/asm_construct/probe_fmaheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_scalar_admission_modal.py`](../../../tests/asm_construct/probe_sm100_scalar_admission_modal.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `imul__RRR_RRR` *(ALT)* | `0x224` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :Rb` |
| `imul__RUR_RUR` *(ALT)* | `0x1c24` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :URb` |
| `imul__RsIR_RIR` *(ALT)* | `0x824` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra *:Sb` |
| `imul_wide__RRR_RRR` *(ALT)* | `0x225` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :Rb` |
| `imul_wide__RUR_RUR` *(ALT)* | `0x1c25` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :URb` |
| `imul_wide__RsIR_RIR` *(ALT)* | `0x825` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IMAD_Imm_Rc`, ``SIDL_NAMES@IMAD_Rb_Rc`, ``SIDL_NAMES@IMAD_URb_Rc`, ``SIDL_NAMES@IMAD_WIDE_Imm_Rc`, ``SIDL_NAMES@IMAD_WIDE_Rb_Rc`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`imul__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | *7 |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `imul__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imul__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imul__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imul__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul_wide__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imul_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imul_wide__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imul_wide__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul_wide__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul_wide__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imul_wide__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul_wide__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imul_wide__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul_wide__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul_wide__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imul_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `IMUL` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/imul.md`](../../sm90/instr/imul.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
