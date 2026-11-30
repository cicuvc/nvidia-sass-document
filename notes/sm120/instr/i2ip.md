# I2IP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`I2IP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x239`, `0x839`, `0x1c39`, **18 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed integer to narrower integer:** `Rd = saturate(relu(truncate(Rb, dstfmt)))` — converts
from S32 and packs several destination elements into one 32-bit register.  Three packing
densities share opcode 0x239 and are selected by `dstfmt`:

- base family: 4×8b or 2×16b (`U8`/`S8`/`U16`/`S16`);
- `24` family: 8×4b (`U4`/`S4`, INT4 quantisation);
- `28` family: 16×2b (`U2`/`S2`, INT2 quantisation).

`satrelu` is `nosatrelu` by default and `RELU` in the ALT classes (clamp negatives to 0); the
base 8/16-bit family additionally carries an `.H0`/`.H1` extract bit, while the 4- and 2-bit
families expose only the limited extract form.  `dstfmt` sits at [77:76], `srcfmt` (S32 = 0)
at [73] ([`sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics).

The dumped sm_120 encoding has **18 CLASS**: 3 families × {`nosatrelu`, `relu` ALT} × 3 operand
shapes (register `0x239`, uniform-B and immediate), all with the four operands `Rd, Ra, Rb, Rc`.
It stays `INST_TYPE_COUPLED_MATH` with `MIN_WAIT_NEEDED = 0` (this note's *Properties* table).

## Measured behaviour

- **No I2IP-specific measurement exists.**  The instruction is covered by the pipe-level sweeps
  only; no test executes an assembled `I2IP` variant against a reference, so the packing
  densities, the `.RELU` clamp and the extract bit are unverified on silicon
  ([`sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the pipe-level facts that do apply: I2IP is an **ALU Heavy**
  operation (+128 on the `aluheavy` NCU counter, no FMA/MIO contribution, about 0.5 inst/clock
  before RF-source costs) ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — its result reaches another ALU-Heavy consumer and an ALU-Lite consumer at gap 2
  (`IABS`, `I2I`, `I2IP` are the only producers in that early class), and an FMA-Lite consumer
  at 3 fine / **4 safe coarse** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the packed conversion path carries no XU credit, so it cannot queue behind
  `MUFU`/MIO traffic ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.SAT.H0`, `S8.RELU.H1`, `S4.SAT.24`, and `U2.SAT.28` match the exact `UI2IP` packing model ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **30** sm_90 CLASS variant(s) vs **18** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a39`, `0xa39`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `I2IP` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `I2IP` 3× |
| architecture note | [`sm100/instr/i2ip.md`](../../sm100/instr/i2ip.md) | mentions `I2IP` 2× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `i2ip_24__RRR_RRR` | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :Rb :Rc [/extract_limited]` |
| `i2ip_24__RUR_RUR` | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :URb :Rc [/extract_limited]` |
| `i2ip_24__RsIR_RIR` | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra *:Sb :Rc [/extract_limited]` |
| `i2ip_24_relu__RRR_RRR` *(ALT)* | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :Rb :Rc [/extract_limited]` |
| `i2ip_24_relu__RUR_RUR` *(ALT)* | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :URb :Rc [/extract_limited]` |
| `i2ip_24_relu__RsIR_RIR` *(ALT)* | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra *:Sb :Rc [/extract_limited]` |
| `i2ip_28__RRR_RRR` | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :Rb :Rc [/extract_limited]` |
| `i2ip_28__RUR_RUR` | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :URb :Rc [/extract_limited]` |
| `i2ip_28__RsIR_RIR` | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra *:Sb :Rc [/extract_limited]` |
| `i2ip_28_relu__RRR_RRR` *(ALT)* | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :Rb :Rc [/extract_limited]` |
| `i2ip_28_relu__RUR_RUR` *(ALT)* | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :URb :Rc [/extract_limited]` |
| `i2ip_28_relu__RsIR_RIR` *(ALT)* | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra *:Sb :Rc [/extract_limited]` |
| `i2ip__RRR_RRR` | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :Rb :Rc /EXTRACT("H0"):extract_limited` |
| `i2ip__RUR_RUR` | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra :URb :Rc /EXTRACT("H0"):extract_limited` |
| `i2ip__RsIR_RIR` | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU("nosatrelu"):satrelu :Rd :Ra *:Sb :Rc /EXTRACT("H0"):extract_limited` |
| `i2ip_relu__RRR_RRR` *(ALT)* | `0x239` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :Rb :Rc /EXTRACT("H0"):extract_limited` |
| `i2ip_relu__RUR_RUR` *(ALT)* | `0x1c39` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra :URb :Rc /EXTRACT("H0"):extract_limited` |
| `i2ip_relu__RsIR_RIR` *(ALT)* | `0x839` | `[/dstfmt] [/srcfmt] /SATRELU_RELU("nosatrelu_relu"):satrelu :Rd :Ra *:Sb :Rc /EXTRACT("H0"):extract_limited` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@I2IP_Ib`, ``SIDL_NAMES@I2IP_Rb`, ``SIDL_NAMES@I2IP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`i2ip_24__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [78:76] | `dstfmt` | 3 | *dstfmt |
| [75:74] | `iswzA` | 2 | `satrelu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [73:72] | `memType` | 2 | `extract_limited` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `i2ip_24__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip_24__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip_24__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip_24__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_24__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_24__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip_24_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip_24_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24_relu__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip_24_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_24_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_24_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_24_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_24_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_24_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_24_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_24_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_24_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip_28__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip_28__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip_28__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_28__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_28__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip_28_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip_28_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28_relu__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip_28_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_28_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_28_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_28_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_28_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_28_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_28_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_28_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_28_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2ip_relu__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `i2ip_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_relu__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2ip_relu__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `i2ip_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2ip_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `i2ip_relu__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `i2ip_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `i2ip_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2ip_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `i2ip_relu__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
