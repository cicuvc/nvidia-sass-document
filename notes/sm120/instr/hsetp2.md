# HSETP2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HSETP2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x234`, `0x434`, `0x1e34`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 compare-to-predicate:** this one has no register destination at all
(`IDEST_SIZE = 0`, the `Rd` field at [23:16] is a gap) — the comparison lands in the predicate
file.  Per lane `Pv = (Ra.h0 <cmp> Rc.h0)` and `Pv+1 = (Ra.h1 <cmp> Rc.h1)`, with `Pu` as the
first per-lane predicate slot and a third output `Pp` for the uniform-scale result.  `H_AND`
[71] replaces HSET2's `bval` and AND-reduces the two lane bools instead of writing them
separately; `bop` [70:69] is present on the base CLASSes and dropped by the `noBop` ALTs.
`cmp` [79:76] is the same 4-bit FCMP set, `ofmt` [65:64] admits `F16_V2`/`BF16_V2`, `ftz` is
[80], and both `Ra` and the `iswzB_as_C` slot take negate/absolute plus a swizzle.

The sm_120 dump keeps `RR` 0x234, `RI` 0x434 and `RU` 0x1e34 in four families (base, `fixed`,
`noBop`, `noBop_fixed`) = 12 CLASS; the sm_90 const-bank forms `RC` 0x634 and `RCx` 0x1634 are
absent from it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the default (non-`H_AND`) form writes the two lanes separately:
  `P0` is the lane-0 compare and `P1` the lane-1 compare — `LT (T,T)` → `P0`∧`P1` true,
  `LT (T,F)` → `P0` true, `P1` false (verified with predicated MOVs)
  ([`sm90/instr/hsetp2.md`](../../sm90/instr/hsetp2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.H_AND` sets `P0` to the AND of both lane bools while `P1` still carries the
  other lane's bool per the ISWZ swizzle: `H_AND (T,T)` → `P0` true, `H_AND (T,F)` → `P0` false.
- **RTX 5090** — the full `cmp.bop` modifier is mandatory, e.g. `.LT.AND`; a plain `.LT` does not
  match and therefore does not assemble.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**, i.e. the packed
  compare/minmax body executes on ALU Heavy
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — being the only one of this batch that produces predicates, HSETP2 is measured on
  the predicate matrix, not the GPR one: as an arithmetic predicate producer it reaches the
  ALU-Heavy `P2R` loopback at **gap 2**, an ALU-Lite selector (`SEL ..., P0`) at 3 fine /
  **4 coarse**, and an instruction guard or CBU branch at 7 fine / **12 coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **Not measured on the sm_120 part**: the `RU`/`RI` forms and the `NUM`/`NAN`/`LTU`/`EQU`/
  `LEU`/`GTU`/`NEU`/`GEU`/`T`/`F` conditions; ptxas prefers an `HSET2` + `LOP3` pattern for
  predicate extraction, so no compiler vector exists for them.
- **RTX 5090 (GB202, sm_120)** — all 16 `FCMP` conditions (`F`–`T`, including ordered vs unordered NaN handling on both halfword lanes) verified ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RC`, `RCx`.

sm_90-only encodings: `0x1634`, `0x634`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hsetp2.md`](../../sm90/instr/hsetp2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `HSETP2` 4× |
| architecture note | [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) | mentions `HSETP2` 3× |
| architecture note | [`sm100/instr/hsetp2.md`](../../sm100/instr/hsetp2.md) | mentions `HSETP2` 2× |
| decoder | [`tools/decode_hset2.py`](../../../tools/decode_hset2.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hsetp2__RI` | `0x434` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1 [!]:Pp` |
| `hsetp2__RR` | `0x234` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hsetp2__RU` | `0x1e34` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hsetp2_fixed__RI` *(ALT)* | `0x434` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1 [!]:Pp` |
| `hsetp2_fixed__RR` *(ALT)* | `0x234` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hsetp2_fixed__RU` *(ALT)* | `0x1e34` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hsetp2_noBop__RI` *(ALT)* | `0x434` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hsetp2_noBop__RR` *(ALT)* | `0x234` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hsetp2_noBop__RU` *(ALT)* | `0x1e34` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hsetp2_noBop_fixed__RI` *(ALT)* | `0x434` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hsetp2_noBop_fixed__RR` *(ALT)* | `0x234` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hsetp2_noBop_fixed__RU` *(ALT)* | `0x1e34` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt [/cmp] /H_AND("noh_and"):h_and /FTZ("noftz"):ftz :Pu :Pv [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HSETP2_Imm`, ``SIDL_NAMES@HSETP2_Rb`, ``SIDL_NAMES@HSETP2_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hsetp2__RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [65:64] | `ofmt` | 2 | `ofmt` |
| [79:76] | `cmp` | 4 | `cmp` |
| [71:71] | `bval` | 1 | `h_and` |
| [80:80] | `ftz` | 1 | `ftz` |
| [70:69] | `bop` | 2 | `bop` |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | Sc convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
| [47:32] | `Sb` | 16 | Sc1 convertFloatType(ofmt == `OFMT_F16_V2_BF16_V2@BF16_V2, E8M7Imm, F16Imm) |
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
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hsetp2_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hsetp2_noBop_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hsetp2_noBop_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hsetp2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
