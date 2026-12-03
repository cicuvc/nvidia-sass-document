# F2I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`F2I` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x305`, `0x311`, `0x905`, `0x911`, `0x1d05`, `0x1d11`, **48 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Scalar float-to-integer conversion on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): converts `F16`, `BF16`, `F32`, or `F64` source `[-][||]src` to signed/unsigned 8/16/32/64-bit integer `Rd` (`{Rd, Rd+1}` for 64-bit destinations) under `Round3` rounding (`.ROUND`=0 nearest-even, `.FLOOR`=1 toward `−∞`, `.CEIL`=2 toward `+∞`, `.TRUNC`=3 toward `0`), with optional `.FTZ` (flush denormal input) and `.NTZ` (`NaN → 0`).  Default assembler form is `S32.F32.ROUND`.  On `sm_120`, constant-bank forms (`Cb`, `CXb`) are removed relative to `sm_90`.

## Measured behaviour

- **F32 & Round3 / FTZ conversions (GB202, sm_120):** verified all four `Round3` modes (`.ROUND`, `.FLOOR`, `.CEIL`, `.TRUNC`) on `S32.F32` (ties, halves, integer bounds), `.FTZ` denormal flushing, and `U32.F32.TRUNC` (negative saturates to `0`).  ([`sm90/instr/f2i.md`](../../sm90/instr/f2i.md), [`tests/asm_construct/test_conversions.py`](../../../tests/asm_construct/test_conversions.py).)
- **Native F16 / BF16 conversion & `.NTZ` (RTX 5090, GB202, sm_120):** `F2I.{S32,U32}.{F16,BF16}.{ROUND,FLOOR,CEIL,TRUNC}.{H0,H1}` execute natively on GB202: `+2.5` (`H0`) rounds to `2/2/3/2`, `-2.5` (`H1`) rounds to `-2/-3/-2/-2` (`0` for `U32`), and `.NTZ` maps `NaN` (`0x7e00` / `0x7fc0`) to `0`.  ([`sm90/instr/f2i.md`](../../sm90/instr/f2i.md), [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py).)
- **MIO/MUFU queue throughput & scoreboard (GB202, sm_120):** independent `F2I` issue cadence is ~8 cycles/op on `VQ_MUFU`; result visibility is enforced dynamically via `dst_wr_sb` / `req_bit_set` (`ORDERED_ZERO`), and `F2I → I2FP → FFMA → F2I` recirculation measures 13 cycles/iter.  ([`sm90/instr/f2i.md`](../../sm90/instr/f2i.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)

## sm_90 ↔ sm_120

Present in both dumps: **80** sm_90 CLASS variant(s) vs **48** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `CXb_16b`, `CXb_32b`, `CXb_64b`, `CXb_bf16`, `Cb_16b`, `Cb_32b`, `Cb_64b`, `Cb_bf16`.

sm_90-only encodings: `0x1b05`, `0x1b11`, `0xb05`, `0xb11`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/f2i.md`](../../sm90/instr/f2i.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § In-order MUFU-queue scoreboard optimisation (empirical), § Latency vs sequence (empirical, `tests/f2i_lat_test.cu`), § Verified encodings (`tests/f2i_test.cu`, sm_90) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| architecture note | [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md) | mentions `F2I` 6× |
| architecture note | [`sm89/scalar_math_pipelines.md`](../../sm89/scalar_math_pipelines.md) | mentions `F2I` 3× |
| architecture note | [`sm90/arch/scoreboards.md`](../../sm90/arch/scoreboards.md) | mentions `F2I` 3× |
| test / probe | [`tests/f2i_lat_test.cu`](../../../tests/f2i_lat_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/f2i_test.cu`](../../../tests/f2i_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_queue_depth.py`](../../../tests/asm_construct/probe_mio_queue_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_topology.py`](../../../tests/asm_construct/probe_mio_topology.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `f2i_Rd64__IU_32b` | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64__Ib_16b` | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd F16Imm(64):Sb` |
| `f2i_Rd64__Ib_64b` | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64__Ib_bf16` | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64__Rb_16b` | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_Rd64__Rb_32b` | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_Rd64__Rb_64b` | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_Rd64__Rb_bf16` | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_Rd64__URb_16b` | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i_Rd64__URb_32b` | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_Rd64__URb_64b` | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_Rd64__URb_bf16` | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i_Rd64_swap__IU_32b` *(ALT)* | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64_swap__Ib_16b` *(ALT)* | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd F16Imm(64):Sb` |
| `f2i_Rd64_swap__Ib_64b` *(ALT)* | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64_swap__Ib_bf16` *(ALT)* | `0x911` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_Rd64_swap__Rb_16b` *(ALT)* | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_Rd64_swap__Rb_32b` *(ALT)* | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_Rd64_swap__Rb_64b` *(ALT)* | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_Rd64_swap__Rb_bf16` *(ALT)* | `0x311` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_Rd64_swap__URb_16b` *(ALT)* | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i_Rd64_swap__URb_32b` *(ALT)* | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_Rd64_swap__URb_64b` *(ALT)* | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_Rd64_swap__URb_bf16` *(ALT)* | `0x1d11` | `/FTZ("noftz"):ftz [/dstfmt] [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i__IU_32b` | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i__Ib_16b` | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd F16Imm(64):Sb` |
| `f2i__Ib_64b` | `0x911` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i__Ib_bf16` | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i__Rb_16b` | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i__Rb_32b` | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i__Rb_64b` | `0x311` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i__Rb_bf16` | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i__URb_16b` | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i__URb_32b` | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i__URb_64b` | `0x1d11` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i__URb_bf16` | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i_swap__IU_32b` *(ALT)* | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_swap__Ib_16b` *(ALT)* | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd F16Imm(64):Sb` |
| `f2i_swap__Ib_64b` *(ALT)* | `0x911` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_swap__Ib_bf16` *(ALT)* | `0x905` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd :Sb` |
| `f2i_swap__Rb_16b` *(ALT)* | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_swap__Rb_32b` *(ALT)* | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_swap__Rb_64b` *(ALT)* | `0x311` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb` |
| `f2i_swap__Rb_bf16` *(ALT)* | `0x305` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `f2i_swap__URb_16b` *(ALT)* | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `f2i_swap__URb_32b` *(ALT)* | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_swap__URb_64b` *(ALT)* | `0x1d11` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb` |
| `f2i_swap__URb_bf16` *(ALT)* | `0x1d05` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :Rd [-] [||] :URb /HSEL("H0"):hsel` |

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
| `SIDL_NAME` | ``SIDL_NAMES@F2I64_I`, ``SIDL_NAMES@F2I64_R`, ``SIDL_NAMES@F2I64_URb`, ``SIDL_NAMES@F2I_I`, ``SIDL_NAMES@F2I_R`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FMA64`, `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`f2i_Rd64__IU_32b`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [76:75]+[72:72] | `dstfmt` | 3 | *dstfmt |
| [86:84] | `cop` | 3 | *srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `ntz` |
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
| `f2i_Rd64__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__IU_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Ib_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Ib_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Ib_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Ib_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Ib_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Ib_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Ib_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Rb_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Rb_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `f2i_Rd64__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__Rb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__Rb_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__Rb_bf16` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__URb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__URb_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__URb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__URb_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__URb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__URb_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__URb_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64__URb_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `f2i_Rd64__URb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64__URb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64__URb_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__IU_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Ib_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Ib_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Ib_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Ib_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Ib_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Ib_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Ib_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Rb_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64_swap__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64_swap__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Rb_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64_swap__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64_swap__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `f2i_Rd64_swap__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__Rb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__Rb_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__Rb_bf16` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_Rd64_swap__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64_swap__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__URb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__URb_16b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__URb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__URb_32b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64_swap__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__URb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__URb_64b` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__URb_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64_swap__URb_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `f2i_Rd64_swap__URb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_Rd64_swap__URb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_Rd64_swap__URb_bf16` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `f2i_Rd64_swap__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_Rd64_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_Rd64_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Ib_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Ib_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Ib_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Ib_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `f2i__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__Rb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__Rb_bf16` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__URb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__URb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__URb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__URb_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i__URb_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `f2i__URb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i__URb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__IU_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Ib_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Ib_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Ib_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Ib_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Rb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Rb_16b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_swap__Rb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_swap__Rb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Rb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Rb_32b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_swap__Rb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Rb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Rb_64b` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_swap__Rb_64b` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `f2i_swap__Rb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__Rb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__Rb_bf16` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2i_swap__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_swap__Rb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__URb_16b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__URb_32b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_swap__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__URb_64b` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__URb_64b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_swap__URb_64b` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `f2i_swap__URb_64b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `f2i_swap__URb_bf16` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2i_swap__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2i_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `f2i_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
