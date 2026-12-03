# F2F — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`F2F` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x304`, `0x310`, `0x904`, `0x910`, `0x1d04`, `0x1d10`, **24 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Legacy scalar floating-point format conversion on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): converts between `F32`, `F16`, `BF16`, `E8M7`, `E6M9`, and `F64` (`F2F.dstfmt.srcfmt[.FTZ][.rnd] Rd, [-][||]Rb`), with rounding via `Round1` (`RN` default), optional `.FTZ`, and source negate/abs.  Modern `ptxas` prefers `F2FP` on `int_pipe` for FP32/FP16/BF16 conversions; `F2F` remains the MUFU-dispatched scalar form (including `F64` conversions).  On `sm_120`, constant-bank forms are removed relative to `sm_90`.

## Measured behaviour

- **Format conversion semantics (GB202, sm_120):** `F2F.F16.F32`, `F2F.F32.F16`, `F2F.BF16.F32`, and `F2F.F32.BF16` verified bit-exact against Python references; 16-bit results land in `Rd[15:0]` with `RN` rounding by default.  ([`sm90/instr/f2f.md`](../../sm90/instr/f2f.md), [`tests/asm_construct/test_conversions.py`](../../../tests/asm_construct/test_conversions.py).)
- **MIO/XU queue topology & scoreboard (GB202, sm_120):** executes on `mio_pipe` (`VQ_MUFU`, decoupled RD/WR scoreboards); consumers must wait on `dst_wr_sb` via `req_bit_set`.  ([`sm90/instr/f2f.md`](../../sm90/instr/f2f.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)

## sm_90 ↔ sm_120

Present in both dumps: **40** sm_90 CLASS variant(s) vs **24** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCXR_RCXR`, `R_C16_R_RCR`, `R_C32_R_RCR`, `R_CX16_R_RCXR`, `R_CX32_R_RCXR`.

sm_90-only encodings: `0x1b04`, `0x1b10`, `0xb04`, `0xb10`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/f2f.md`](../../sm90/instr/f2f.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Empirical status, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| architecture note | [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md) | mentions `F2F` 6× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `F2F` 2× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `F2F` 2× |
| test / probe | [`tests/asm_construct/probe_mio_queue_depth.py`](../../../tests/asm_construct/probe_mio_queue_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_topology.py`](../../../tests/asm_construct/probe_mio_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_urf_cross_pipe.py`](../../../tests/asm_construct/probe_urf_cross_pipe.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_conversions.py`](../../../tests/asm_construct/test_conversions.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `f2f_f32_downconvert__RIR_RIR` | `0x904` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f32_downconvert__RRR_RRR` | `0x304` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb` |
| `f2f_f32_downconvert__RUR_RUR` | `0x1d04` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb` |
| `f2f_f32_upconvert__RIR_RIR` | `0x904` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f32_upconvert__RRR_RRR` | `0x304` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2f_f32_upconvert__RUR_RUR` | `0x1d04` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2f_f32_upconvert_swap__RIR_RIR` *(ALT)* | `0x904` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f32_upconvert_swap__RRR_RRR` *(ALT)* | `0x304` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2f_f32_upconvert_swap__RUR_RUR` *(ALT)* | `0x1d04` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2f_f64_downconvert__RIR_RIR` | `0x910` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f64_downconvert__RRR_RRR` | `0x310` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb` |
| `f2f_f64_downconvert__RUR_RUR` | `0x1d10` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb` |
| `f2f_f64_upconvert__R_32I_R_RIR` | `0x910` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f64_upconvert__R_I16_R_RIR` | `0x910` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f64_upconvert__R_R16_R_RRR` | `0x310` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2f_f64_upconvert__R_R32_R_RRR` | `0x310` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb` |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `0x1d10` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2f_f64_upconvert__R_UR32_R_RUR` | `0x1d10` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb` |
| `f2f_f64_upconvert_swap__R_32I_R_RIR` *(ALT)* | `0x910` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f64_upconvert_swap__R_I16_R_RIR` *(ALT)* | `0x910` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd :Sb` |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` *(ALT)* | `0x310` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2f_f64_upconvert_swap__R_R32_R_RRR` *(ALT)* | `0x310` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd [-] [||] :Rb` |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` *(ALT)* | `0x1d10` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2f_f64_upconvert_swap__R_UR32_R_RUR` *(ALT)* | `0x1d10` | `/FTZ("noftz"):ftz /F64.F32ONLY:dstfmt.srcfmt /Round1("RN"):rnd :Rd [-] [||] :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_B_SIZE` | `16`, `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@F2F64_Imm`, ``SIDL_NAMES@F2F64_R`, ``SIDL_NAMES@F2F64_URb`, ``SIDL_NAMES@F2F_Imm`, ``SIDL_NAMES@F2F_R`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FMA64`, `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`f2f_f32_downconvert__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [86:84]+[77:75] | `dstfmt.srcfmt` | 6 | *dstfmt.srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `Rd` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `f2f_f32_downconvert__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_downconvert__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_downconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_downconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f32_downconvert__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_downconvert__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_downconvert__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f32_downconvert__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f32_upconvert__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f32_upconvert__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f32_upconvert__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f32_upconvert__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert_swap__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert_swap__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert_swap__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert_swap__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f32_upconvert_swap__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f32_upconvert_swap__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f32_upconvert_swap__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f32_upconvert_swap__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f32_upconvert_swap__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f32_upconvert_swap__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_downconvert__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_downconvert__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_downconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_downconvert__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f64_downconvert__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `f2f_f64_downconvert__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_downconvert__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_downconvert__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f64_downconvert__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `f2f_f64_downconvert__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_32I_R_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_32I_R_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_32I_R_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_I16_R_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_I16_R_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_I16_R_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_R16_R_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_R16_R_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_R16_R_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f64_upconvert__R_R16_R_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f64_upconvert__R_R16_R_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_R32_R_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_R32_R_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_R32_R_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f64_upconvert__R_R32_R_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f64_upconvert__R_UR16_R_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert__R_UR32_R_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert__R_UR32_R_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert__R_UR32_R_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f64_upconvert__R_UR32_R_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_32I_R_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_32I_R_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_32I_R_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_I16_R_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_I16_R_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_I16_R_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f64_upconvert_swap__R_R16_R_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_R32_R_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_R32_R_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_R32_R_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2f_f64_upconvert_swap__R_R32_R_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2f_f64_upconvert_swap__R_UR16_R_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2f_f64_upconvert_swap__R_UR32_R_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2f_f64_upconvert_swap__R_UR32_R_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2f_f64_upconvert_swap__R_UR32_R_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2f_f64_upconvert_swap__R_UR32_R_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
