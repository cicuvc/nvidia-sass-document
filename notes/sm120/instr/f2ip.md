# F2IP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`F2IP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x243`, `0x443`, `0x843`, `0x1c43`, `0x1e43`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**F32 to packed 8-bit integer on the integer pipe:** `Rd = trunc/round((float)Rb, dstfmt)` —
the reverse of `I2FP`, with two 8-bit results merged into one 32-bit destination.  The source is
always F32; the destination is `U8` or `S8` (`dstfmt` 0/1) ([`sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics).

Modifiers, as the sm_120 dump exposes them:

- `.rnd` at [79:78] — `ROUND` (round to nearest) or `TRUNC` (towards zero);
- `dstfmt` (`op`) at [77:76] — `U8` = 0, `S8` = 1;
- `.RELU` at [75] — clamp negatives to 0, and it is **illegal for an unsigned destination**
  (`ILLEGAL_INSTR_ENCODING_ERROR`: ".RELU cannot be specified for unsigned destination type");
- `.NTZ` at [74] and the `.H0`-defaulted extract bit at [72] — dump tokens only; nothing in the
  repo measures what they select.

The dumped sm_120 encoding has **5 CLASS** — `RRR` 0x243, `RRI` 0x443, `RIR` 0x843, `RUR`
0x1c43 and `RRU` 0x1e43 — all four-operand (`Rd, Ra, Rb, Rc`), whereas the sm_90 note records
nine mostly two-register forms; the sm_90 `RRC`/`RRCx`/`RCR`/`RCxR` const-bank shapes are gone.
The dump keeps `INST_TYPE_COUPLED_MATH` and `MIN_WAIT_NEEDED = 0`.

## Measured behaviour

- **No F2IP-specific measurement exists.**  The instruction appears in the pipe-level probes only;
  no test runs an assembled `F2IP` variant and compares the packed bytes, so the merge order, the
  extract bit, ROUND-vs-TRUNC and saturating behaviour are unverified on silicon
  ([`sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that does apply: F2IP is an **ALU Heavy**
  operation (+128 on the `aluheavy` NCU counter, nothing on the FMA or MIO counters, about
  0.5 inst/clock before RF-source costs)
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090** — its result needs the normal cross-leaf path: gap 2 to another ALU-Heavy
  instruction, but 3 fine / **4 safe coarse** to an ALU-Lite consumer and to an FMA-Lite
  consumer — unlike the narrow `I2I`/`I2IP` results, which cross at 2
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § ALU-Lite consumer, § FMA-Lite consumer).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.ROUND.H0` and `S8.TRUNC.RELU.H1` match the exact `UF2IP` packing model ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **5** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`, `RRC`, `RRCx`.

sm_90-only encodings: `0x1643`, `0x1a43`, `0x643`, `0xa43`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `F2IP` 4× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `F2IP` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `F2IP` 3× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `f2ip__RIR` | `0x843` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :Rd :Ra :Sb :Rc /EXTRACT("H0"):extract` |
| `f2ip__RRI` | `0x443` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :Rd :Ra :Rb :Sc /EXTRACT("H0"):extract` |
| `f2ip__RRR` | `0x243` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :Rd :Ra :Rb :Rc /EXTRACT("H0"):extract` |
| `f2ip__RRU` | `0x1e43` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :Rd :Ra :Rb :URc /EXTRACT("H0"):extract` |
| `f2ip__RUR` | `0x1c43` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :Rd :Ra :URb :Rc /EXTRACT("H0"):extract` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@F2IP_Ib`, ``SIDL_NAMES@F2IP_Ic`, ``SIDL_NAMES@F2IP_Rb`, ``SIDL_NAMES@F2IP_URb`, ``SIDL_NAMES@F2IP_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`f2ip__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `dstfmt` |
| [79:78] | `stride` | 2 | `rnd` |
| [74:74] | `watch` | 1 | `ntz` |
| [75:75] | `sz` | 1 | `relu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [72:72] | `e` | 1 | `extract` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `f2ip__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `f2ip__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `f2ip__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2ip__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2ip__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2ip__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2ip__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2ip__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `f2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `f2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `f2ip__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2ip__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2ip__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2ip__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2ip__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `f2ip__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `f2ip__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `f2ip__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2ip__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2ip__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2ip__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2ip__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `f2ip__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2ip__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `f2ip__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `f2ip__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `f2ip__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2ip__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2ip__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `f2ip__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `f2ip__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `f2ip__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2ip__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `f2ip__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `f2ip__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `f2ip__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `f2ip__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `f2ip__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `f2ip__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `f2ip__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `f2ip__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `f2ip__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
