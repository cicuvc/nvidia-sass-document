# HSET2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`HSET2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x233`, `0x433`, `0x1e33`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 compare-and-set:** per halfword lane,
`Rd.hN = (Ra.hN <cmp> Rc.hN) ? true_val : false_val`.  `cmp` [79:76] is the full 4-bit FCMP set
(F, LT, EQ, LE, GT, NE, GE, NUM, NAN, LTU, EQU, LEU, GTU, NEU, GEU, T).  `bval` [71] selects the
true/false representation (`BM` = bool mask, `BF` = bool float); `bop` [70:69] selects how the
two per-lane bools are combined (AND/OR/XOR), and the separate `noBop` ALT CLASSes drop that
field entirely.  `ftz` is [80], `ofmt` is 2 bits but sits at [65:64] — *not* at HFMA2/HADD2's
[85],[78] — and admits `F16_V2`/`BF16_V2`.  `Ra` and the `C` operand (the `iswzB_as_C` slot)
both take negate/absolute and their own swizzle.  A third predicate output `Pp` carries the
uniform-scale compare result.

The sm_120 dump keeps `RR` 0x233, `RI` 0x433 and `RU` 0x1e33 in four families (base, `fixed`,
`noBop`, `noBop_fixed`) = 12 CLASS; the sm_90 const-bank forms `RC` 0x633 and `RCx` 0x1633 are
absent from it.  ptxas always emits `Bop = AND`, `BVal = BF`, `Pp = PT`, i.e. `setp.{cmp}.f16x2` → `HSET2.BF.{CMP}.AND Rd, Ra, Rc, PT`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `BVal` on this chip is **not** what the encoding table implies:
  `BM` (default) gives true = **`0xffffffff`** and false = 0, while `BF` gives true =
  **`0x3c003c00`** (= 1.0 as 2×fp16) and false = 0
  ([`sm90/instr/hset2.md`](../../sm90/instr/hset2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `Bop` does not match its enum names either (default `H1_H0`, per-lane bools
  `b0`/`b1`): `AND` is per-lane passthrough (`h0=b0`, `h1=b1`, no combine), `OR` is always true
  (`0xffffffff`) regardless of the inputs, and `XOR` is per-lane NOT (`h0=¬b0`, `h1=¬b1`).  With
  explicit `H0_H0` so both lanes compute one bool `b`: `AND(b,b)=b`, `OR(b,b)=T`, `XOR(b,b)=¬b`.
  Treat this as observed hardware behaviour — the `bop` field values are correctly encoded.
- **RTX 5090** — ISWZ works on both operands (A and the `iswzB_as_C` slot); the `EQ`, `GE`, `GT`,
  `NE`, `LT` and `LE` variants all function, and `FTZ` flushes denormals.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**: packed compare/minmax
  executes on ALU Heavy, so the static `FP16_OPS` latency row is a separate conservative
  classification, not the execution pipeline
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — as an ALU-Heavy GPR producer HSET2 is visible to a same-leaf (`IADD3`) consumer
  at **gap 2**, to an ALU-Lite consumer at 3 fine / **4 safe coarse**, and to an FMA-Lite
  consumer (`FADD Rd, result, RZ`) at **2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured on the sm_120 part**: the `RU`/`RI` forms and the `NUM`/`NAN`/`LTU`/`EQU`/
  `LEU`/`GTU`/`NEU`/`GEU`/`T`/`F` conditions — no compiler-generated vector exists for them.

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RC`, `RCx`.

sm_90-only encodings: `0x1633`, `0x633`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hset2.md`](../../sm90/instr/hset2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Compiler behavior (ptxas, sm_90, CUDA 13.1), § Verified encodings (cuobjdump, sm_90), § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `HSET2` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `HSET2` 3× |
| architecture note | [`sm100/instr/hset2.md`](../../sm100/instr/hset2.md) | mentions `HSET2` 2× |
| decoder | [`tools/decode_hset2.py`](../../../tools/decode_hset2.py) | bit-exact decode against real encodings |
| test / probe | [`tests/hset2_test.cu`](../../../tests/hset2_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hset2__RI` | `0x433` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1 [!]:Pp` |
| `hset2__RR` | `0x233` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hset2__RU` | `0x1e33` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hset2_fixed__RI` *(ALT)* | `0x433` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1 [!]:Pp` |
| `hset2_fixed__RR` *(ALT)* | `0x233` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hset2_fixed__RU` *(ALT)* | `0x1e33` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz [/bop] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hset2_noBop__RI` *(ALT)* | `0x433` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hset2_noBop__RR` *(ALT)* | `0x233` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hset2_noBop__RU` *(ALT)* | `0x1e33` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hset2_noBop_fixed__RI` *(ALT)* | `0x433` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sc :Sc1` |
| `hset2_noBop_fixed__RR` *(ALT)* | `0x233` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rc /ISWZA("H1_H0"):iswzB_as_C` |
| `hset2_noBop_fixed__RU` *(ALT)* | `0x1e33` | `/OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /BVal("BM"):bval [/cmp] /FTZ("noftz"):ftz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HSET2_Imm`, ``SIDL_NAMES@HSET2_Rb`, ``SIDL_NAMES@HSET2_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hset2__RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [65:64] | `ofmt` | 2 | `ofmt` |
| [71:71] | `bval` | 1 | `bval` |
| [79:76] | `cmp` | 4 | `cmp` |
| [80:80] | `ftz` | 1 | `ftz` |
| [70:69] | `bop` | 2 | `bop` |
| [23:16] | `Rd` | 8 | `Rd` |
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
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2_fixed__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2_fixed__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `hset2_fixed__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop_fixed__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop_fixed__RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop_fixed__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop_fixed__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop_fixed__RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop_fixed__RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop_fixed__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hset2_noBop_fixed__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hset2_noBop_fixed__RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hset2_noBop_fixed__RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hset2_noBop_fixed__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .FTZ may not be specified) |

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
