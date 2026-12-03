# HADD2_32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HADD2_32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x430`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Immediate-addend packed FP16x2 add:** the `_32I` form of `HADD2`,
`Rd.hN = Ra.hN + imm.hN`.  The addend is a pair of 16-bit fields at [63:48] and [47:32] instead
of an `Rc` register, so `Ra` is the only register source — it keeps negate/absolute and its
`iswzA` swizzle.  There is no `iswzB`-as-`C` slot and hence no second-operand sign control, and
no accumulate-side swizzle.

`ftz` [80] and `sat` [77] are selectable; `ofmt` exists as a field but is hard-wired to `0`
(source `0` in the dump's bit map), so the output is always F16x2 and the register form's
`.F32` widening mode does not exist in this CLASS.  Opcode 0x430; the sm_120 dump adds a
`hadd2_32i_fixed_` ALT CLASS beside `hadd2_32i_` (2 CLASS, against 1 in the sm_90 dump), the two
differing only in modifier fields.

## Measured behaviour

- No measurement exists for `HADD2_32I` itself: its note is still `Evidence: spec`, probe
  `sm_90_instructions.txt` via `sm90.json`, with no hardware run recorded
  ([`sm90/instr/hadd2_32i.md`](../../sm90/instr/hadd2_32i.md)).
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that applies is the one for the whole
  immediate packed-add form: it follows the uniform packed matrix, so the ALU-Lite, ALU-Heavy,
  FMA-Lite and FMA-Heavy consumers all see the settled architectural packed result at gap 2,
  with gap 1 reading the old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — it is explicitly *not* one of the immediate forms with an exposed
  early-input node: the ordinary register packed forms and immediate `HADD2_32I` do not expose
  the `Ra`-at-gap-2 behaviour that `HMUL2_32I`/`HFMA2_32I` show at ALU Heavy
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **Not measured on the sm_120 part**: the register form of the same family is verified
  ([`sm90/instr/hadd2.md`](../../sm90/instr/hadd2.md) § Verified: semantics verified (SM120)),
  but its non-`.F32` packed-output encodings — including this immediate one — have no verified
  vector yet: ptxas lowers `add.f16x2` to `HFMA2.MMA`, so they need hand-built ELFs.
- **RTX 5090 (GB202, sm_120)** — dual-F16 immediate form (`0x430`) verified: first immediate adds to lane `H1`, second to lane `H0`, and `.SAT` clamps both lanes to `[0.0, 1.0]` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `hadd2_32i_fixed_`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hadd2_32i.md`](../../sm90/instr/hadd2_32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`sm100/instr/hadd2_32i.md`](../../sm100/instr/hadd2_32i.md) | mentions `HADD2_32I` 2× |
| architecture note | [`sm103/instr/hadd2_32i.md`](../../sm103/instr/hadd2_32i.md) | mentions `HADD2_32I` 2× |
| architecture note | [`sm107/instr/hadd2_32i.md`](../../sm107/instr/hadd2_32i.md) | mentions `HADD2_32I` 2× |
| test / probe | [`tests/asm_construct/probe_fp16_latency.py`](../../../tests/asm_construct/probe_fp16_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hadd2_32i_` *(ALT)* | `0x430` | `/FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sc F16Imm(64):Sc1` |
| `hadd2_32i_fixed_` *(ALT)* | `0x430` | `/FTZ("noftz"):ftz /SAT("nosat"):sat :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sc F16Imm(64):Sc1` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HADD2_Imm` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hadd2_32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | 0 |
| [80:80] | `ftz` | 1 | `ftz` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | `Sc` |
| [47:32] | `Sb` | 16 | `Sc1` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hadd2_32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2_32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hadd2_32i_fixed_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hadd2_32i_fixed_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hadd2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hadd2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `hadd2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `HADD2_32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/hadd2_32i.md`](../../sm90/instr/hadd2_32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
