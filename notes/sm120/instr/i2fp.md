# I2FP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`I2FP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x245`, `0x845`, `0x1c45`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer to F32 on the integer pipe:** `Rd = (float)Rb`, the modern replacement for the legacy
`mio_pipe` `I2F` — ptxas emits `I2FP` for `(float)int_val` / `cvt.f32.u32`.  Single conversion,
so there is no packing; the destination is always F32.

- `srcfmt` at [85:84],[74]: 4 = `U32`, 5 = `S32`.
- `dstfmt` (`sz`) at [77:75]: 2 = `F32` only.
- `.rnd` at [79:78]: RN = 0, RZ = 3 — only these two are legal
  ([`sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Modifiers).

The dumped sm_120 encoding has **4 CLASS**: `RRR` 0x245, `RUR` 0x1c45 (uniform `URb`) and
`RsIR`/`RuIR`, which share opcode 0x845 (32-bit immediate).  The sm_90 `RCR`/`RCxR` const-bank
forms have no sm120 CLASS.  The dump keeps `INST_TYPE_COUPLED_MATH` (coupled scoreboard, no
variable-latency retype) and `MIN_WAIT_NEEDED = 0` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — I2FP executes on **ALU Heavy**, not on MIO/XU: it adds exactly
  +128 to the `aluheavy` NCU counter, and the dot-vs-conversion split is resolved —
  `F2FP/F2IP/I2FP/I2I/I2IP` are "ALU-Heavy operations, not FMA or MIO conversions"
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — bypass boundaries from the isolated per-gap sweeps: gap 2 to another ALU-Heavy
  consumer (`IADD3`), and 3 fine / **4 safe coarse** to an ALU-Lite consumer and to an FMA-Lite
  consumer (`FADD`) — it is *not* in the fast gap-2 crossing class that `IABS`/`I2I`/`I2IP`
  reach ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the measured local limit is about 0.5 inst/clock on the fixed ALU-Heavy packed
  conversion path before RF-source costs, with no XU credit involved
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **Not measured** on any host: the conversion value itself.  No test compares an assembled
  `I2FP` result against a reference, so the U32/S32 handling and the RN/RZ rounding of
  halfway cases are unverified ([`sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `I2FP.F32.S32` under `.RN` (`0x4f000000`) and `.RZ` (`0x4effffff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **6** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`.

sm_90-only encodings: `0x1a45`, `0xa45`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `I2FP` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `I2FP` 3× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `I2FP` 2× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_topology.py`](../../../tests/asm_construct/probe_mio_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `i2fp__RRR` | `0x245` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :Rd :Rb` |
| `i2fp__RUR` | `0x1c45` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :Rd :URb` |
| `i2fp__RsIR` | `0x845` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :Rd *:Sb` |
| `i2fp__RuIR` | `0x845` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :Rd *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@I2FP_Ib`, ``SIDL_NAMES@I2FP_Rb`, ``SIDL_NAMES@I2FP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`i2fp__RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:75] | `sz` | 3 | `dstfmt` |
| [85:84]+[74:74] | `srcfmt` | 3 | `srcfmt` |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `Rd` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `i2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `i2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `i2fp__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `i2fp__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2fp__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2fp__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `i2fp__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `i2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `i2fp__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `i2fp__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2fp__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2fp__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2fp__RsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `i2fp__RsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `i2fp__RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2fp__RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2fp__RuIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `i2fp__RuIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `i2fp__RuIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2fp__RuIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
