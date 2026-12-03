# HMNMX2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HMNMX2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x240`, `0x840`, `0x1c40`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 min/max:** `Rd.F16x2 = minmax(Ra.F16x2, Rb.F16x2)` — one min or max per halfword
lane on two packed registers, the two-input counterpart of the three-input `VHMNMX`.  Which of
the two is returned is the `Pg` guard's own polarity (`PT` selects min, `!PT` max); there is no
`cmp`-style condition field.  Modifiers are `ofmt` (`F16_V2`/`BF16_V2` in the sm_120 dump),
`ftz`, `nan` (`.NAN` propagate vs. treat-NaN-as-the-other-operand), `xorsign`, and independent
`iswzA`/`iswzB` swizzles plus negate/absolute on `Ra` and `Rb`.

Four mode families share the base opcode 0x240: plain, `fixed` (fixed bound operand), `pred`
(adds the per-lane selection predicates `Pu`/`Pv` on top of the `Pp` output) and `pred_fixed`.
The mode distinction lives in modifier bits, not in the opcode, so the dump lists `RRR`,
`RIR` and `RUR` forms across the four families = 12 CLASS.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole semantics set is verified on the RRR form
  ([`test_hset_hmnmx.py`](../../../tests/asm_construct/test_hset_hmnmx.py)).  min (`PT`) / max
  (`!PT`) on `(2,5)` vs `(3,7)` gives min `(2,5)` and max `(3,7)`, with mixed lanes verified
  ([`sm90/instr/hmnmx2.md`](../../sm90/instr/hmnmx2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.XORSIGN` selects by *signed value*, then returns `|selected|` with
  `sign = sign(a) XOR sign(b)`: `min(5,−3)→−3`, `min(−5,−3)→+5`, `max(5,−3)→−5`,
  `max(−5,3)→−3`.
- **RTX 5090** — `.NAN` propagates NaN (NaN input → NaN output); the default (nonan) treats NaN
  as the "other" operand, so `min(NaN,2)→2`.  ISWZ on both operands and negate/absolute on
  `Ra`/`Rb` both work.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**: packed compare/minmax
  executes on ALU Heavy, so the static `FP16_OPS` latency row is a separate conservative
  classification rather than the execution pipeline
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — as an ALU-Heavy GPR producer HMNMX2 is visible to a same-leaf (`IADD3`)
  consumer at **gap 2**, to an ALU-Lite consumer at 3 fine / **4 safe coarse**, and to an
  FMA-Lite consumer at **2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).

## sm_90 ↔ sm_120

Present in both dumps: **20** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`.

sm_90-only encodings: `0x1a40`, `0xa40`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hmnmx2.md`](../../sm90/instr/hmnmx2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`sm90/arch/usched_latency.md`](../../sm90/arch/usched_latency.md) | mentions `HMNMX2` 5× |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `HMNMX2` 4× |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `HMNMX2` 3× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_raw_vector_recheck.py`](../../../tests/asm_construct/probe_scalar_raw_vector_recheck.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hmnmx2__RIR` | `0x840` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [!]:Pp` |
| `hmnmx2__RRR` | `0x240` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2__RUR` | `0x1c40` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_fixed__RIR` *(ALT)* | `0x840` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [!]:Pp` |
| `hmnmx2_fixed__RRR` *(ALT)* | `0x240` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_fixed__RUR` *(ALT)* | `0x1c40` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_pred__RIR` | `0x840` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [!]:Pp` |
| `hmnmx2_pred__RRR` | `0x240` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_pred__RUR` | `0x1c40` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_pred_fixed__RIR` *(ALT)* | `0x840` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [!]:Pp` |
| `hmnmx2_pred_fixed__RRR` *(ALT)* | `0x240` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZA("H1_H0"):iswzB [!]:Pp` |
| `hmnmx2_pred_fixed__RUR` *(ALT)* | `0x1c40` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/isA] :Rd :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZA("H1_H0"):iswzB [!]:Pp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@HMNMX2_Ib`, ``SIDL_NAMES@HMNMX2_Rb`, ``SIDL_NAMES@HMNMX2_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hmnmx2__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | `ofmt` |
| [80:80] | `ftz` | 1 | `ftz` |
| [81:81] | `input_reg_sz_32_dist` | 1 | `nan` |
| [82:82] | `memdesc` | 1 | `xorsign` |
| [65:65] | `isA` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | Sb convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
| [47:32] | `Sb` | 16 | Sb1 convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_fixed__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_fixed__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_fixed__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_fixed__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_fixed__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_fixed__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_fixed__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_fixed__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred_fixed__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred_fixed__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred_fixed__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred_fixed__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred_fixed__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hmnmx2_pred_fixed__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmnmx2_pred_fixed__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hmnmx2_pred_fixed__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is .BF16_V2 then .FTZ may not be specified) |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hmnmx2_pred_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
