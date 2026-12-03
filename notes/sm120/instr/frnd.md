# FRND — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FRND` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x307`, `0x313`, `0x907`, `0x913`, `0x1d07`, `0x1d13`, **24 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Scalar float-to-integer-valued-float rounding on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): `Rd = round_rnd([-][||]Rb)` within the same floating-point format (`F16`, `BF16`, `F32`, or `F64`), with optional `.FTZ` and `Round3` rounding (`.ROUND`=0 nearest-even, `.FLOOR`=1 toward `−∞`, `.CEIL`=2 toward `+∞`, `.TRUNC`=3 toward `0`).  On `sm_120`, constant-bank forms are removed relative to `sm_90`.

## Measured behaviour

- **Exact `Round3` mapping & `ptxas` emission (RTX 5090, GB202, sm_120):** `nvcc --cubin -arch=sm_120` emits `FRND` (`ROUND`), `FRND.FLOOR`, `FRND.CEIL`, and `FRND.TRUNC` directly for `rintf` / `floorf` / `ceilf` / `truncf`.  All four `Round3` encodings verified on `±2.7, ±2.5, ±1.5, ±0.5`: `ROUND` (`0`) = IEEE-754 RN, `FLOOR` (`1`) = RM, `CEIL` (`2`) = RP, `TRUNC` (`3`) = RZ, preserving `-0.0`.  ([`sm90/instr/frnd.md`](../../sm90/instr/frnd.md), [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py).)
- **Decoupled scoreboard (GB202, sm_120):** executes on `mio_pipe` (`VQ_MUFU`); consumers wait on `dst_wr_sb` via `req_bit_set`.  ([`sm90/instr/frnd.md`](../../sm90/instr/frnd.md).)

## sm_90 ↔ sm_120

Present in both dumps: **40** sm_90 CLASS variant(s) vs **24** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `bf16_C`, `bf16_CXb`, `f16_C`, `f16_CXb`, `f32_C`, `f32_CXb`, `f64_C`, `f64_CXb`.

sm_90-only encodings: `0x1b07`, `0x1b13`, `0xb07`, `0xb13`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/frnd.md`](../../sm90/instr/frnd.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: silicon-verified Round3 mapping and ptxas emission (RTX 5090, SM120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `FRND` 2× |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `frnd__bf16_I` | `0x907` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd__bf16_R` | `0x307` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `frnd__bf16_URb` | `0x1d07` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `frnd__f16_I` | `0x907` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd F16Imm(64):Sb` |
| `frnd__f16_R` | `0x307` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `frnd__f16_URb` | `0x1d07` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `frnd__f32_I` | `0x907` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd__f32_R` | `0x307` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd [-] [||] :Rb` |
| `frnd__f32_URb` | `0x1d07` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd [-] [||] :URb` |
| `frnd__f64_I` | `0x913` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd__f64_R` | `0x313` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb` |
| `frnd__f64_URb` | `0x1d13` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb` |
| `frnd_swap__bf16_I` *(ALT)* | `0x907` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd_swap__bf16_R` *(ALT)* | `0x307` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `frnd_swap__bf16_URb` *(ALT)* | `0x1d07` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `frnd_swap__f16_I` *(ALT)* | `0x907` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd F16Imm(64):Sb` |
| `frnd_swap__f16_R` *(ALT)* | `0x307` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb /HSEL("H0"):hsel` |
| `frnd_swap__f16_URb` *(ALT)* | `0x1d07` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb /HSEL("H0"):hsel` |
| `frnd_swap__f32_I` *(ALT)* | `0x907` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd_swap__f32_R` *(ALT)* | `0x307` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd [-] [||] :Rb` |
| `frnd_swap__f32_URb` *(ALT)* | `0x1d07` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :Rd [-] [||] :URb` |
| `frnd_swap__f64_I` *(ALT)* | `0x913` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd :Sb` |
| `frnd_swap__f64_R` *(ALT)* | `0x313` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :Rb` |
| `frnd_swap__f64_URb` *(ALT)* | `0x1d13` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :Rd [-] [||] :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@FRND64_I`, ``SIDL_NAMES@FRND64_R`, ``SIDL_NAMES@FRND64_URb`, ``SIDL_NAMES@FRND_I`, ``SIDL_NAMES@FRND_R`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FMA64`, `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`frnd__bf16_I`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [86:84]+[77:75] | `dstfmt.srcfmt` | 6 | *fmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `Rd` |
| [47:32] | `Sb` | 16 | `Sb convertFloatType(1==1, E8M7Imm, E8M7Imm)` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `frnd__bf16_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__bf16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__bf16_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__bf16_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd__bf16_R` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd__bf16_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__bf16_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__bf16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd__bf16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd__bf16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f16_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f16_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f16_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd__f16_R` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd__f16_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f16_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd__f16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd__f16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f32_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f32_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f32_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f32_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd__f32_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f32_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f32_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd__f32_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f64_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f64_I` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd__f64_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f64_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f64_R` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd__f64_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd__f64_R` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `frnd__f64_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd__f64_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd__f64_URb` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd__f64_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd__f64_URb` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `frnd__f64_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__bf16_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__bf16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__bf16_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__bf16_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd_swap__bf16_R` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd_swap__bf16_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__bf16_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__bf16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd_swap__bf16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd_swap__bf16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f16_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f16_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f16_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd_swap__f16_R` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd_swap__f16_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f16_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd_swap__f16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `frnd_swap__f16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f32_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f32_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f32_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f32_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd_swap__f32_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f32_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f32_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd_swap__f32_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f64_I` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f64_I` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd_swap__f64_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f64_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f64_R` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd_swap__f64_R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `frnd_swap__f64_R` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `frnd_swap__f64_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `frnd_swap__f64_URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `frnd_swap__f64_URb` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `frnd_swap__f64_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `frnd_swap__f64_URb` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `frnd_swap__f64_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
