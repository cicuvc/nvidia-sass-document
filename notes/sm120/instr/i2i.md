# I2I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`I2I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x238`, `0x838`, `0x1c38`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer to narrower integer, single result:** `Rd = saturate(truncate(Rb, dstfmt))` — source
always S32, destination U8, S8, U16 or S16.  `.SAT` enables clamping to the destination range;
without it the behaviour is plain truncation/wrap-around, and `I2I` produces one value, not a
packed register (`I2IP` is the packed form)
([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Semantics).

`dstfmt` is a 2-bit field at [77:76] — 0 = `U8`, 1 = `S8`, 2 = `U16`, 3 = `S16` — and it is the
only format field in the sm_120 layout (`op`); the source side has no selector
([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Modifiers).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x238, `RUR` 0x1c38 (uniform `URb`) and
`RsIR` 0x838 (32-bit immediate).  The sm_90 `RCR`/`RCxR` const-bank forms have no sm120 CLASS.
The dump keeps `INST_TYPE_COUPLED_MATH`, `ISRC_B/IDEST_SIZE = 32` and `MIN_WAIT_NEEDED = 0`
(this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the saturation model is silicon-verified in
  `tests/asm_construct/test_conversions.py`: `I2I.SAT.<U8|S8|U16|S16>` clamps to [0,255],
  [-128,127], [0,65535] and [-32768,32767] for negative inputs, overflow and INT_MIN/INT_MAX —
  clamp, no wrap — with `dstfmt` at instruction bits [77:76]
  ([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — `int_pipe` is `COUPLED`, so a consumer of an `LDC`-loaded input must wait the
  load's scoreboard through `req`; a plain stall gap is not enough (the first hand-written
  attempt read the stale value)
  ([`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — the result is one of only three narrow ALU-Heavy classes with an early ALU-Lite
  crossing: gap 2 to another ALU-Heavy instruction *and* gap 2 to an ALU-Lite consumer (`IABS`,
  `I2I`, `I2IP`), while an FMA-Lite consumer needs 3 fine / **4 safe coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § ALU-Lite consumer, § FMA-Lite consumer).
- **RTX 5090** — I2I adds exactly +128 to the `aluheavy` NCU counter and nothing to FMA/MIO,
  at about 0.5 inst/clock ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **Not measured**: the non-`.SAT` (truncating) encoding — every silicon case used `I2I.SAT`, so
  wrap-around behaviour for an explicit no-saturation form is unverified.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S8.SAT` sign-extends to 32-bit (`-200 → 0xffffff80`) and `U8.SAT` zero-extends (`300 → 0x000000ff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a38`, `0xa38`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/i2i.md`](../../sm90/instr/i2i.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `I2I` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `I2I` 3× |
| architecture note | [`sm100/instr/i2i.md`](../../sm100/instr/i2i.md) | mentions `I2I` 2× |
| test / probe | [`tests/i2i_direct.cu`](../../../tests/i2i_direct.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/i2i_raw.cu`](../../../tests/i2i_raw.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/i2i_test.cu`](../../../tests/i2i_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `i2i__RRR_RRR` | `0x238` | `[/dstfmt] [/srcfmt] [/SAT] :Rd :Rb` |
| `i2i__RUR_RUR` | `0x1c38` | `[/dstfmt] [/srcfmt] [/SAT] :Rd :URb` |
| `i2i__RsIR_RIR` | `0x838` | `[/dstfmt] [/srcfmt] [/SAT] :Rd *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@I2I_Ib`, ``SIDL_NAMES@I2I_Rb`, ``SIDL_NAMES@I2I_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`i2i__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `dstfmt` |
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
| `i2i__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2i__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `i2i__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `i2i__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `i2i__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2i__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `i2i__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `i2i__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `i2i__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
