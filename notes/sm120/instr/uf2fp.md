# UF2FP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UF2FP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x12ba`, `0x14ba`, `0x18ba`, **22 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed float→float conversion:** converts one or two uniform float sources
into packed narrow floats (`F16`, `BF16`, `TF32`, `E4M3`, `E5M2`) and, in the merge modes,
combines the result with a selected half of `URc` (`URd`'s old value is **never** read — every
form writes a full 32-bit `URd`).  The 22 dumped CLASSes cover five families:

- **`PACK_AB`** (`F16.F32`, `BF16.F32`): `URd = (cvt(URa) << 16) | cvt(URb)` — `URa` in the
  upper half `[31:16]`, `URb` (or `Sb`) in the lower half `[15:0]`.  Supports `.RN`/`.RZ`,
  `.RELU` (clamps negative to `+0.0`), and `.SATFINITE` (clamps overflow to max finite, e.g.
  `±65504` = `0x7bff`/`0xfbff` for `F16`).
- **`MERGE_C`** (`F16.F32`, `BF16.F32`): converts `URb` (or `Sb`) into `URd[15:0]` and copies
  the selected 16-bit half of `URc` into `URd[31:16]`: `.H0` → `((URc & 0xFFFF) << 16) | cvt(URb)`,
  `.H1` → `(URc & 0xFFFF0000) | cvt(URb)`.
- **`PACK_B`** (`TF32.F32`): rounds F32 `URb`/`Sb` to TF32 (10-bit mantissa, clearing bits
  `[12:0]`) under `.RN` or `.RZ`.
- **`PACK_AB_MERGE_C`** (`E4M3.F32`, `E5M2.F32`): converts `URa` → `[15:8]` and `URb` → `[7:0]`
  and fills `[31:16]` from `URc.H0` (shifted left 16) or `URc.H1` (kept in place).  Without
  `.SATFINITE`, overflow yields `0x7f` (NaN) in `E4M3` and `0x7c` (+Inf) in `E5M2`; with
  `.SATFINITE`, `E4M3` clamps to `±448` (`0x7e`/`0xfe`).
- **`UNPACK_B_MERGE_C`** (`E4M3.F16`, `E5M2.F16`) and **`UNPACK_B`** (`F16.E4M3`, `F16.E5M2`):
  `UNPACK_B_MERGE_C` downconverts packed `F16x2` in `URb` (`H1` → `[15:8]`, `H0` → `[7:0]`) and
  merges `URc.H0`/`H1` into `[31:16]`; `UNPACK_B` extracts two FP8 bytes from `URb.H0` (`[15:0]`)
  or `URb.H1` (`[31:16]`) and upconverts to packed `F16x2` in `URd`.

Format and mode fields: `dstfmt` [77:75] (`DSTFMT_uf2fp`, default F16 per the ALT classes),
`srcfmt` [85:84] (`Float32`, default F32), `merge` [90:89]+[78] (3 bits), `rndMode` [81:79]
(`RNDMODE_RN_RZ`, default RN; the 8-bit families carry `RNONLY`), `extract` [72] (HSEL, default
`H0`), plus `relu` [74] and `satfinite`.  `IDEST_SIZE` 32, sources 32-bit, `udp_pipe`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2FP` is in the conversion row of the 46-form sweep: 256
  independent operations in exactly 261 clocks, one per clock after a five-clock timing boundary,
  and "all tested conversion forms" retain that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202, sm_120)** — all five mode families (`PACK_AB`, `MERGE_C`, `PACK_B` TF32,
  `PACK_AB_MERGE_C`, `UNPACK_B_MERGE_C`, `UNPACK_B`) across `F16`, `BF16`, `TF32`, `E4M3`, and
  `E5M2`, together with `.H0`/`.H1` lane selection, `.RN`/`.RZ`, `.RELU`, and `.SATFINITE`, are
  silicon-verified against the full-32-bit write model above — `MERGE_C` reads the upper half
  strictly from `URc`, never from the prior `URd`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **22** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uf2fp.md`](../../sm90/instr/uf2fp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/uf2fp.md`](../../sm100/instr/uf2fp.md) | mentions `UF2FP` 2× |
| architecture note | [`sm103/instr/uf2fp.md`](../../sm103/instr/uf2fp.md) | mentions `UF2FP` 2× |
| architecture note | [`sm107/instr/uf2fp.md`](../../sm107/instr/uf2fp.md) | mentions `UF2FP` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uf2fp_8b_upconvert__URIUR` | `0x18ba` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :Sb /EXTRACT("H0"):extract` |
| `uf2fp_8b_upconvert__URURUR` | `0x12ba` | `/RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URb /EXTRACT("H0"):extract` |
| `uf2fp__URIUR` | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URa :Sb` |
| `uf2fp__URURUR` | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URa :URb` |
| `uf2fp_default_dst_src__URIUR` *(ALT)* | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT_uf2fp("F16"):dstfmt /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URa :Sb` |
| `uf2fp_default_dst_src__URURUR` *(ALT)* | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT_uf2fp("F16"):dstfmt /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URa :URb` |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :Sb :URc /EXTRACT("H0"):extract` |
| `uf2fp_f16_to_8b_downconvert__URURI` | `0x14ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URb :Sc /EXTRACT("H0"):extract` |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URb :URc /EXTRACT("H0"):extract` |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URa :Sb :URc /EXTRACT("H0"):extract` |
| `uf2fp_f32_to_8b_downconvert__URURI` | `0x14ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URa :URb :Sc /EXTRACT("H0"):extract` |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNONLY("RN"):rndMode :URd :URa :URb :URc /EXTRACT("H0"):extract` |
| `uf2fp_merge_c__URIUR` | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :Sb :URc /EXTRACT("H0"):extract` |
| `uf2fp_merge_c__URURI` | `0x14ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb :Sc` |
| `uf2fp_merge_c__URURUR` | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb :URc /EXTRACT("H0"):extract` |
| `uf2fp_merge_c_default_dst_src__URIUR` *(ALT)* | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT_uf2fp("F16"):dstfmt /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :Sb :URc /EXTRACT("H0"):extract` |
| `uf2fp_merge_c_default_dst_src__URURI` *(ALT)* | `0x14ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT_uf2fp("F16"):dstfmt /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb :Sc` |
| `uf2fp_merge_c_default_dst_src__URURUR` *(ALT)* | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu /DSTFMT_uf2fp("F16"):dstfmt /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb :URc /EXTRACT("H0"):extract` |
| `uf2fp_tf32__URIUR` | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :Sb` |
| `uf2fp_tf32__URURUR` | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] [/srcfmt] [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb` |
| `uf2fp_tf32_default_src__URIUR` *(ALT)* | `0x18ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :Sb` |
| `uf2fp_tf32_default_src__URURUR` *(ALT)* | `0x12ba` | `/SATFINITE("nosatfinite"):satfinite /RELU("norelu"):relu [/dstfmt] /Float32("F32"):srcfmt [/merge] /RNDMODE_RN_RZ("RN"):rndMode :URd :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UF2FP_Ib`, ``SIDL_NAMES@UF2FP_Ic`, ``SIDL_NAMES@UF2FP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uf2fp_8b_upconvert__URIUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [82:82] | `memdesc` | 1 | *0 |
| [74:74] | `watch` | 1 | `relu` |
| [77:75] | `sz` | 3 | `dstfmt` |
| [85:84] | `mode` | 2 | *srcfmt |
| [90:89]+[78:78] | `merge` | 3 | *merge |
| [81:79] | `rndMode` | 3 | `rndMode` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | *255 |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [72:72] | `e` | 1 | `extract` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uf2fp_8b_upconvert__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_8b_upconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_8b_upconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_8b_upconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_8b_upconvert__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_8b_upconvert__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_8b_upconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_8b_upconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_8b_upconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp__URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_default_dst_src__URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f16_to_8b_downconvert__URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_f16_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f16_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f16_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f32_to_8b_downconvert__URURI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp_f32_to_8b_downconvert__URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_f32_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f32_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_f32_to_8b_downconvert__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c__URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_merge_c__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c__URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_merge_c__URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_merge_c__URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_merge_c__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c_default_dst_src__URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_merge_c_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c_default_dst_src__URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_merge_c_default_dst_src__URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c_default_dst_src__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_merge_c_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_merge_c_default_dst_src__URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2fp_merge_c_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_merge_c_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_merge_c_default_dst_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_tf32__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_tf32__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_tf32__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_tf32__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_tf32__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_tf32_default_src__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_tf32_default_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2fp_tf32_default_src__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2fp_tf32_default_src__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2fp_tf32_default_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `uf2fp_tf32_default_src__URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
