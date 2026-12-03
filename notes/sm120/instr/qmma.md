# QMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`QMMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x27a`, `0x47a`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP8 tensor-core MMA:** `D = A × B + C` at m16n8k16 or m16n8k32, with `srcFmtA` and
`srcFmtB` selecting a format independently per operand.  The sm_120 dump has six CLASSes on
two opcodes: `0x27a` covers dense, the `row_A`/`col_B` alternate and both 2:4-sparse forms
(sparse adds `Re` plus a `sparseId`), while `0x47a` covers the block-scaled `.SF` forms,
which add `Re` (scale-A), `Rh` (scale-B) and the uniform selector `URi` and fix
`scaleVectorSz` to `1X`.  `size` [76:75] is 16816 or 16832; 16816 admits only E5M2/E4M3, and
`.16832` with 8-bit data limits `sparseId`.  `Rd`/`Rc` are 128-bit (four f32) and `Rc` is
alignment-checked.

The format enum is **not** the dump's `SRCFMTA_qmma` 0..5 order: probed on SM120 it is
**E4M3=0, E3M4=1, E2M3=2, E5M2=4, E3M2=5, E2M1=6**, grouped by mantissa width
([`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA.SF; same enum in
[`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `QMMA.16832.F32.E4M3.E4M3` matches nvcc `mma.sync`
  m16n8k32 e4m3: A=B=1.0 with C=10..13 gives 42,43,44,45 (32 k-products), A=2.0 gives
  74,75,76,77, A=0 gives C alone, and the data bits [0:104] equal nvcc's
  (`0x000000020404727a`) ([`test_qmma.py`](../../../tests/asm_construct/test_qmma.py)).
- **RTX 5090** — fp8 inputs carry no special values: the all-ones exponent is ordinary
  (`0x7C` = 384, `0x7E` = 448), only the fully all-ones byte `0x7F`/`0xFF` is NaN
  (canonical `0x7FFFFFFF`), there is no fp8 infinity, and only the FP32 accumulator
  propagates NaN/inf.  The FDA machinery otherwise matches HMMA, the model is bit-exact on
  random signed fragments including exp-15 patterns, and the layout reuses HMMA's 16-bit
  packing — each slot splits into two fp8, byte *i* pairs only with byte *i*, 4 k per pair
  ([`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA (fp8) extension).
- **RTX 5090** — block scaling (`0x47a`, `QMMA.SF…E8`) is real: E8M0 `0x7F`/`0x80`/`0x7E`
  scale A·B by 1×/2×/0.5×, `Re`×`Rh` composes (2×2 → 4×, 2×0.5 → 1×), and `URi`'s low 2
  bits pick which of the four E8M0 bytes of `Re` feeds the block (`sel=0..3` →
  74,75,76,77 / 42,43,44,45 / 42,43,44,45 / C alone for `Re=0x017F7F80`; `URZ` selects
  byte 0); the encoding matches nvcc's `block_scale` lowering
  ([`test_qmma_sf.py`](../../../tests/asm_construct/test_qmma_sf.py)).
- **RTX 5090** — QMMA shares the HMMA tensor subpipe and its 32-clock admission floor
  (`tensor_subpipe_hmma` 16384 for 512 instructions; a mixed HMMA+QMMA pair still reports
  32768), and its cold A/B/C sources cost 1.85 clocks/instruction over all-RZ
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — the result is not scoreboarded, like HMMA: the harness pads the
  destination with NOPs before reading `Rd`
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
  subpipes).
- **Not measured**: the F16 destination (`dstfmt`) path, the sparse `sparseId` layout, and
  the row/col alternate's numerical effect; every functional test uses dense F32.
- **RTX 5090 (GB202, sm_120)** — `QMMA.16816.F16.E4M3.E4M3` (`1.0 * 2.0, K=16`, FP16 destination) verified on silicon, producing exact `32.0` per accumulator lane ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`QMMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `QMMA` 19× |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `QMMA` 15× |
| architecture note | [`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) | mentions `QMMA` 3× |
| decoder | [`tools/decode_qmma.py`](../../../tools/decode_qmma.py) | bit-exact decode against real encodings |
| model / tooling | [`tools/hmma_model.py`](../../../tools/hmma_model.py) | reference model or solver for the instruction |
| test / probe | [`tests/asm_construct/test_qmma.py`](../../../tests/asm_construct/test_qmma.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_tensor_admission_depth.py`](../../../tests/asm_construct/probe_tensor_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_tensor_math_throttle.py`](../../../tests/asm_construct/probe_tensor_math_throttle.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `qmma_` | `0x27a` | `[/size] [/dstfmt] [/srcFmtA] [/srcFmtB] :Rd [-] :Ra [-] :Rb :Rc [!]:UPp` |
| `qmma_rowcol_` *(ALT)* | `0x27a` | `[/size] [/dstfmt] [/srcFmtA] [/srcFmtB] :Rd [-] :Ra [/row_A] [-] :Rb [/col_B] :Rc [!]:UPp` |
| `qmma_scale_` | `0x47a` | `[/sf] [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] [/scalefmt] /ONLY1X("1X"):scaleVectorSz :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re :Rh :URi` |
| `qmma_sp_` | `0x27a` | `[/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re *:sparseId` |
| `qmma_sp_rowcol_` *(ALT)* | `0x27a` | `[/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] :Rd [-] :Ra [/row_A] [-] :Rb [/col_B] :Rc [!]:UPp :Re *:sparseId` |
| `qmma_sp_scale_` | `0x47a` | `[/sf] [/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] [/scalefmt] /ONLY1X("1X"):scaleVectorSz :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re :Rh :URi *:sparseId` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `128`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16816_16832@"16816") || (size==`SIZE_16816_16832@"16832")))*64`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16832_16864@"16832") || (size==`SIZE_16832_16864@"16864")))*64` |
| `ILABEL_Ra_SIZE` | `128`, `64 + ((size==`SIZE_16816_16832@"16832"))*64`, `64 + ((size==`SIZE_16832_16864@"16864"))*64` |
| `ILABEL_Rb_SIZE` | `128`, `32 + ((size==`SIZE_16816_16832@"16832"))*32`, `64`, `64 + ((size==`SIZE_16832_16864@"16864"))*64` |
| `ILABEL_Rc_SIZE` | `128`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16816_16832@"16816") || (size==`SIZE_16816_16832@"16832")))*64`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16832_16864@"16832") || (size==`SIZE_16832_16864@"16864")))*64` |
| `ILABEL_Re_SIZE` | `32`, `64` |
| `ILABEL_Rh_SIZE` | `32` |
| `ILABEL_URi_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `128`, `64 + ((size==`SIZE_16816_16832@"16832"))*64`, `64 + ((size==`SIZE_16832_16864@"16864"))*64` |
| `ISRC_B_SIZE` | `128`, `32 + ((size==`SIZE_16816_16832@"16832"))*32`, `64`, `64 + ((size==`SIZE_16832_16864@"16864"))*64` |
| `ISRC_C_SIZE` | `128`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16816_16832@"16816") || (size==`SIZE_16816_16832@"16832")))*64`, `64 + (((dstfmt==`FloatNo64@F32)) && ((size==`SIZE_16832_16864@"16832") || (size==`SIZE_16832_16864@"16864")))*64` |
| `ISRC_E_SIZE` | `32`, `64` |
| `ISRC_H_SIZE` | `32` |
| `ISRC_I_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((spformat == `SPFORMAT@REGOFFSET)||(srcFmtA == `SRCFMTA_qmma@E3M4)||(srcFmtB == `SRCFMTA_qmma@E3M4))`, `((srcFmtA == `SRCFMTA_qmma@E3M4)||(srcFmtB == `SRCFMTA_qmma@E3M4))` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@QMMA_Rb_Rc`, ``SIDL_NAMES@QMMA_Rb_Rc_Scale` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`qmma_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | 0 |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [76:75] | `size` | 2 | `size` |
| [77:77] | `ntz` | 1 | `dstfmt` |
| [83:82]+[78:78] | `srcFmtA` | 3 | `srcFmtA` |
| [85:84]+[79:79] | `srcFmtB` | 3 | `srcFmtB` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [73:73] | `sz` | 1 | *0 |
| [74:74] | `watch` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `qmma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `qmma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: size 16816 only allows srcfmt E5M2 or E4M3) |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: size 16816 only allows srcfmt E5M2 or E4M3) |
| `qmma_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_scale_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_scale_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Re is out of range |
| `qmma_scale_` | `OOR_REG_ERROR` | Register Rh is out of range |
| `qmma_scale_` | `OOR_REG_ERROR` | Uniform register URi is out of range |
| `qmma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_sp_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_sp_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_sp_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register Re is out of range |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16832 with 8-bit data requires sparseId <= 1) |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16864 with 8-bit data requires sparseId == 0) |
| `qmma_sp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: size 16832 w/sparse only allows srcfmt E5M2 or E4M3) |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register Re is out of range |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `OOR_REG_ERROR` | Register is out of range |
| `qmma_sp_rowcol_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16832 with 8-bit data requires sparseId <= 1) |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16864 with 8-bit data requires sparseId == 0) |
| `qmma_sp_rowcol_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: size 16832 w/sparse only allows srcfmt E5M2 or E4M3) |
| `qmma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtA field value |
| `qmma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcFmtB field value |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `qmma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `qmma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `qmma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `qmma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Re is out of range |
| `qmma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Re is misaligned |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Register Rh is out of range |
| `qmma_sp_scale_` | `OOR_REG_ERROR` | Uniform register URi is out of range |
| `qmma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `qmma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `qmma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .16864 with 8-bit data requires sparseId == 0) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `QMMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm89`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
