# HMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HMMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x23c`, `0x1e79`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Half-precision tensor-core MMA:** `D = A × B + C` over a 16×8 tile, `K` from {4, 8, 16,
32} by variant and sparsity; the warp is the collective and each of the 32 lanes holds a
fragment of A (`Ra`), B (`Rb`) and the accumulator (`Rc` in, `Rd` out).  `srcfmt` is F16 /
BF16 / TF32 / E6M9 and `dstfmt` the F16 (2-register) or F32 (4-register) accumulator;
BF16/TF32/E6M9 need `dstfmt = F32`, `.1684` is TF32-only and TF32 cannot use `.16816`
([`sm90/instr/hmma.md`](../../sm90/instr/hmma.md) § Modifiers).

The sm_120 dump keeps four CLASSes on two opcodes: dense and 2:4-sparse (sparse adds `Re`
and a 2-bit `id`) crossed with register-file (`0x23c`) and indexed-RF (`0x1e79` →
`R[URd]`, `R[URc]`, `URd == URc` required).  `Ra`/`Rb` take the negate modifier and
`opex` is wired to `reuse_src_b` alone — `Rb.reuse` is the only reuse bit left
([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
subpipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — bit-exact against nvcc `mma.sync`: one m16n8k16 fragment
  with A=B=1.0 and C=10..13 gives 18,19,20,21 in `BF16` but 26,27,28,29 in `F16` — A·B is 8
  (bf16) vs 16 (f16) for the same fragment pattern — and a hand-assembled
  `HMMA.16816.F32.BF16` matches nvcc on data bits [0:104]
  ([`sm90/instr/hmma.md`](../../sm90/instr/hmma.md) § Verified encodings, run as
  [`test_hmma.py`](../../../tests/asm_construct/test_hmma.py)).
- **RTX 5090** — accumulation is the Fused-Dot-Add model: the align step keeps F=25
  fractional bits and the FP32 output truncates (RZ, not RNE) at the 23rd fractional bit,
  so `1.0 + 3·2⁻²⁴` gives `0x3f800001` and `−1.0 + 3·2⁻²⁴` gives `0xbf7ffffe`; NaN gives
  the canonical `0x7fffffff`, `0 × ∞` is NaN, and subnormal f16 inputs are honoured
  (§ Bit-level precision of that note; model in
  [`hmma_model.py`](../../../tools/hmma_model.py)).
- **RTX 5090** — the accumulator result is not scoreboarded: 8 NOP after the HMMA faults
  `0x715` (`CUDA_ERROR_ILLEGAL_INSTRUCTION`) and 16 NOP is reliable (§ Latency of that
  note; assembler rule in [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **RTX 5090** — admission floor is exactly 32 clocks/instruction for
  `HMMA.16816.F32.BF16` (RTX PRO 6000: exactly 16), `T(0)=5`, `T(1)=6`, then about 32 per
  instruction; cold A/B/C sources add about 1.97 clocks/instruction over all-RZ (4.43 on
  the full-rate PRO 6000), and a predicated-off contender keeps its full subpipe-active
  count (§ Queue and credit levels, § Tensor admission and subpipes of that note).
- **RTX 5090** — indexed accumulator: `R[UR4]` with UR4=40 updates {R40,R41,R42,R43} and
  returns the same 26,27,28,29 as the fixed-register form, at identical timing
  (2022/4070/8166/16358 clocks at 64/128/256/512 instructions)
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § No additional visible execution
  resource).
- **Not measured**: the sparse `Re` metadata layout, the indexed-RF descriptor, TF32/E6M9
  numerics, and any `depbar` form of the result wait.
- **RTX 5090 (GB202, sm_120)** — `HMMA.1688.F32.TF32` (`1.0 * 2.0, K=8`) verified on silicon, producing exact `(16.0, 16.0, 16.0, 16.0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hmma.md`](../../sm90/instr/hmma.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (bf16a32, SM120 vs nvcc), § Bit-level precision (MMA-Sim FDA model, verified) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`sm100/arch/tcgen05_as_collector_hmma.md`](../../sm100/arch/tcgen05_as_collector_hmma.md) | mentions `HMMA` 55× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `HMMA` 37× |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `HMMA` 35× |
| decoder | [`tools/decode_hmma.py`](../../../tools/decode_hmma.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_qmma.py`](../../../tools/decode_qmma.py) | bit-exact decode against real encodings |
| model / tooling | [`tools/analyze_tcgen05_as_hmma_worker.py`](../../../tools/analyze_tcgen05_as_hmma_worker.py) | reference model or solver for the instruction |
| model / tooling | [`tools/hmma_model.py`](../../../tools/hmma_model.py) | reference model or solver for the instruction |
| test / probe | [`tests/asm_construct/probe_hmma_indexed_rf.py`](../../../tests/asm_construct/probe_hmma_indexed_rf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hmma_war_read_pressure.py`](../../../tests/asm_construct/probe_hmma_war_read_pressure.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_as_hmma.py`](../../../tests/asm_construct/probe_sm100_as_hmma.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_as_hmma_worker.py`](../../../tests/asm_construct/probe_sm100_as_hmma_worker.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hmma_sparse_` | `0x23c` | `[/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] /SRCFMT("F16"):srcfmt :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re *:id` |
| `hmma_sparse_indexedRF_` | `0x1e79` | `[/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] /SRCFMT("F16"):srcfmt RF:indexURd[:URd] [-] :Ra [-] :Rb RF:indexURc[:URc] [!]:UPp :Re *:id` |
| `hmma_x8_` | `0x23c` | `[/size] [/dstfmt] /SRCFMT("F16"):srcfmt :Rd [-] :Ra [-] :Rb :Rc [!]:UPp` |
| `hmma_x8_indexedRF_` | `0x1e79` | `[/size] [/dstfmt] /SRCFMT("F16"):srcfmt RF:indexURd[:URd] [-] :Ra [-] :Rb RF:indexURc[:URc] [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_INDEX_RF_SIZE` | `(dstfmt == `FloatNo64@F16) ? 64 : ((dstfmt == `FloatNo64@F32) ? 128 : 0)` |
| `IDEST_SIZE` | `32`, `64 + ((dstfmt==`FloatNo64@F32))*64` |
| `ILABEL_Ra_SIZE` | `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_16832@"16832")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_16832@"16816")))*64)`, `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_1684@"16816")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_1684@"1688")))*64)` |
| `ILABEL_Rb_SIZE` | `32 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_1684@"16816")))*32 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_1684@"1688")))*32)`, `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_16832@"16832")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_16832@"16816")))*64)` |
| `ILABEL_Rc_SIZE` | `64 + ((dstfmt==`FloatNo64@F32))*64` |
| `ILABEL_Re_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_16832@"16832")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_16832@"16816")))*64)`, `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_1684@"16816")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_1684@"1688")))*64)` |
| `ISRC_B_SIZE` | `32 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_1684@"16816")))*32 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_1684@"1688")))*32)`, `64 + ((((srcfmt==`SRCFMT@F16) || (srcfmt==`SRCFMT@BF16)) && ((size==`SIZE_1688_16816_16832@"16832")))*64 + (((srcfmt==`SRCFMT@TF32)) && ((size==`SIZE_1688_16816_16832@"16816")))*64)` |
| `ISRC_C_INDEX_RF_SIZE` | `(dstfmt == `FloatNo64@F16) ? 64 : ((dstfmt == `FloatNo64@F32) ? 128 : 0)` |
| `ISRC_C_SIZE` | `32`, `64 + ((dstfmt==`FloatNo64@F32))*64` |
| `ISRC_E_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((spformat == `SPFORMAT@REGOFFSET))`, `(1)` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HMMAx8_IRFd_IRFc`, ``SIDL_NAMES@HMMAx8_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hmma_sparse_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | *sp |
| [81:81] | `input_reg_sz_32_dist` | 1 | `spformat` |
| [78:78]+[75:75] | `size` | 2 | `size` |
| [76:76] | `memdesc` | 1 | `dstfmt` |
| [83:82] | `srcfmt` | 2 | `srcfmt` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [47:40] | `Re` | 8 | `Re` |
| [49:48] | `id` | 2 | `id` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register Re is out of range |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Use of alternate source formats (BF16, TF32) require that dstfmt is F32) |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: TF32 cannot use .16832) |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .1688 can be used with only TF32) |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: #id2 must be 0 or 1 for HMMA.SP.16832) |
| `hmma_sparse_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: #id2 must be 0 or 1 for HMMA.SP.16816.TF32) |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URd and URc must be the same |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register Re is out of range |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_sparse_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Use of alternate source formats (BF16, TF32) require that dstfmt is F32) |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: TF32 cannot use .16832) |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .1688 can be used with only TF32) |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: #id2 must be 0 or 1 for HMMA.SP.16832) |
| `hmma_sparse_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: #id2 must be 0 or 1 for HMMA.SP.16816.TF32) |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `hmma_x8_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmma_x8_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmma_x8_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Use of alternate source formats (BF16, TF32) require that dstfmt is F32) |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: TF32 cannot use .16816) |
| `hmma_x8_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .1684 can be used with only TF32) |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URd and URc must be the same |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `OOR_REG_ERROR` | Register is out of range |
| `hmma_x8_indexedRF_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Use of alternate source formats (BF16, TF32) require that dstfmt is F32) |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: TF32 cannot use .16816) |
| `hmma_x8_indexedRF_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .1684 can be used with only TF32) |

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
