# HFMA2_32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HFMA2_32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x831`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Immediate-multiplier HFMA2:** the `_32I` form of the packed FP16x2 fused multiply-add,
`Rd.hN = Ra.hN * imm.hN + Rc.hN`.  The two 16-bit fields at [63:48] and [47:32] hold the packed
halfword multiplier in place of the `Rb` register, so only `Ra` and the accumulator `Rc` are
read from the register file.  `Ra` keeps negate/absolute and its `iswzA` swizzle; `Rc` keeps
negate/absolute plus `iswzC`.  There is no `iswzB` — the multiplier is a literal.

The modifier set is washed out relative to the register form: `ofmt` is hard-wired (`0`) so the
output is always `F16_V2`, `satrelu` is hard-wired `nosat`, and only `.FMZ`/`.FTZ` remain
selectable; `.iswzA`/`.iswzC` may not be `.F32`.  Opcode 0x831 is shared with
`hfma2__RIR`.  The sm_120 dump adds a `hfma2_32i_fixed_` ALT CLASS beside `hfma2_32i_` (2
CLASS, against 1 in the sm_90 dump); the two differ only in modifier fields.

## Measured behaviour

- No measurement exists for `HFMA2_32I` itself: its note is still `Evidence: spec`, probe
  `sm_90_instructions.txt` via `sm90.json`, with no hardware run recorded
  ([`sm90/instr/hfma2_32i.md`](../../sm90/instr/hfma2_32i.md)).
- **RTX 5090 (GB202, sm_120)** — at the pipe level the immediate multiply form is fast to three
  of the four scalar leaves: the ALU-Lite, FMA-Lite and FMA-Heavy consumers all see the packed
  result at gap 2.  Only ALU Heavy is late, final 3 fine / **4 coarse**, and at gap 2 that
  consumer reads `Ra` exactly (`0x3f803c00` in the probe), not an arithmetic intermediate
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).
- **RTX 5090 (GB202)** — it shares the packed-FP admission domain rather than a leaf of its own:
  coupled packed FP16 exposes approximately **12** outstanding credits per subcore and an
  approximately `0.5`-inst/clock service rate
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090 (GB202)** — the early-input observation above is operand-form-sensitive: the
  ordinary register packed forms and immediate `HADD2_32I` do not expose it, so it cannot be
  generalised to the whole packed family ([`fp16_latency.md`](../fp16_latency.md) § Ordinary
  register forms).
- **RTX 5090 (GB202, sm_120)** — dual-F16 immediate form (`0x831`) verified: first immediate multiplies lane `H1`, second multiplies lane `H0`, then adds `Rc` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `hfma2_32i_fixed_`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hfma2_32i.md`](../../sm90/instr/hfma2_32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) | mentions `HFMA2_32I` 2× |
| architecture note | [`sm100/instr/hfma2_32i.md`](../../sm100/instr/hfma2_32i.md) | mentions `HFMA2_32I` 2× |
| architecture note | [`sm103/instr/hfma2_32i.md`](../../sm103/instr/hfma2_32i.md) | mentions `HFMA2_32I` 2× |
| test / probe | [`tests/asm_construct/probe_fp16_latency.py`](../../../tests/asm_construct/probe_fp16_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_latency_phase.py`](../../../tests/asm_construct/probe_sm100_latency_phase.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hfma2_32i_` *(ALT)* | `0x831` | `/FMZ("nofmz"):fmz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sb F16Imm(64):Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2_32i_fixed_` *(ALT)* | `0x831` | `/FMZ("nofmz"):fmz :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA F16Imm(64):Sb F16Imm(64):Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HFMA2_Imm_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hfma2_32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | *0 |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [79:79]+[77:77] | `satrelu` | 2 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | `Sb` |
| [47:32] | `Sb` | 16 | `Sb1` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [83:83] | `nottid0` | 1 | Rc@absolute |
| [84:84] | `clear` | 1 | Rc@negate |
| [82:81] | `iswzC` | 2 | `iswzC` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hfma2_32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_32i_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_32i_fixed_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_32i_fixed_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_32i_fixed_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_32i_fixed_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `HFMA2_32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/hfma2_32i.md`](../../sm90/instr/hfma2_32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
