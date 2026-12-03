# DFMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DFMA` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x22b`, `0x42b`, `0x82b`, `0x1c2b`, `0x1e2b`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP64 fused multiply-add:** `Rd = Ra * Rb + Rc`; the product takes part in a single rounding
with the addend.  All four operands are 64-bit register pairs (even-aligned, ≠R254).  `.rnd` at
[79:78] = RN (hidden) / RM / RP / RZ — the four modes share one Lo64, only Hi64 `rnd` moves.
Every source takes `-` and `||`: `Ra` negate [72] / absolute [73], `Rb` negate [63] / absolute
[62], `Rc` negate [75] / absolute [74].  `.reuse` on Ra/Rb/Rc lives in the opex table and is
incompatible with DRAIN tokens
([`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) § Modifiers).

The dumped sm_120 encoding has **5 CLASS**: `RRR` 0x22b, `RRsI` 0x42b (addend immediate),
`RsIR` 0x82b (multiplier immediate), `RUR` 0x1c2b (`URb`) and `RRU` 0x1e2b (`URc`).  The four
const-bank shapes of the sm_90 table (`RRC`, `RCR`, `RCxR`, `RRCx`) have no sm120 CLASS; the
sm120 dump also retypes the instruction `INST_TYPE_DECOUPLED_RD_WR_SCBD` / `$VQ_FP64` (this
note's *Properties* table), where the sm_90 note has `INST_TYPE_COUPLED_EMULATABLE`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DFMA is the slowest member of the redirect group: fresh at
  nominal gap **20** in the fine stall-1 NOP stream, *stale/non-stable through 48* in the
  coarse few-NOP layout, permanently fresh only from 56
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — like DADD/DMUL it completes asynchronously into a two-GPR result and releases
  a write scoreboard; the measured gaps describe favourable issue layouts, not a fixed latency
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).
- **RTX 5090** — DFMA adds exactly +128 to the `fp64` NCU counter, so it executes on the one
  exposed FP64 domain shared with CLMAD, DADD, DMUL and DSETP
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **RTX 5090** — the FP64 service row is 7 usable aggregate credits per subcore, at most 4
  consecutive fast admissions from one warp, backend occupancy about 1 instruction/16 clocks
  per SM ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **H100 (GH100, sm_90)** — DFMA is the one FP64 instruction whose admission does not hide the
  yield switch cycle: 2.01 → **3.01** cyc/inst, while DADD (same pipe) does hide it, so the
  extra cycle belongs to DFMA's admission and not to the FP64 datapath
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § yield = 1-cycle warp-switch cost, confirmed on GH100).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump), the `.reuse`
  hint, and operand negation through the PTX front end (the negate/abs bits themselves are
  always available) ([`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **5** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x162b`, `0x1a2b`, `0x62b`, `0xa2b`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90, CUDA 13.1 — full lo64 + hi64) — Evidence `sm90-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`sm90/arch/usched_latency.md`](../../sm90/arch/usched_latency.md) | mentions `DFMA` 16× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `DFMA` 11× |
| architecture note | [`sm90/arch/h20_compute_conflicts.md`](../../sm90/arch/h20_compute_conflicts.md) | mentions `DFMA` 5× |
| decoder | [`tools/decode_dfma.py`](../../../tools/decode_dfma.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_queue_depth.py`](../../../tests/asm_construct/probe_mio_queue_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_fp64_cross_subcore.py`](../../../tests/asm_construct/probe_sm100_fp64_cross_subcore.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `dfma__RRR_RRR` | `0x22b` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rb [-] [||] :Rc` |
| `dfma__RRU_RRU` | `0x1e2b` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rb [-] [||] :URc` |
| `dfma__RRsI_RRI` | `0x42b` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rb :Sc` |
| `dfma__RUR_RUR` | `0x1c2b` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :URb [-] [||] :Rc` |
| `dfma__RsIR_RIR` | `0x82b` | `/Round1("RN"):rnd :Rd [-] [||] :Ra :Sb [-] [||] :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rb_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `ISRC_C_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@DFMA_Imm_Rc`, ``SIDL_NAMES@DFMA_Rb_Imm`, ``SIDL_NAMES@DFMA_Rb_Rc`, ``SIDL_NAMES@DFMA_Rb_URc`, ``SIDL_NAMES@DFMA_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FP64` |

## Encoding

Bit map of the first layout (`dfma__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [62:62] | `Sb_absolute` | 1 | Rb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [74:74] | `watch` | 1 | Rc@absolute |
| [75:75] | `sz` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `dfma__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dfma__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dfma__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dfma__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dfma__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `dfma__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `dfma__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dfma__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dfma__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dfma__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dfma__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dfma__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dfma__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dfma__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `dfma__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `dfma__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `dfma__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `dfma__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dfma__RRsI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dfma__RRsI_RRI` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dfma__RRsI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dfma__RRsI_RRI` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dfma__RRsI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `dfma__RRsI_RRI` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `dfma__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dfma__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dfma__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dfma__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dfma__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dfma__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `dfma__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `dfma__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dfma__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dfma__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dfma__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dfma__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dfma__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dfma__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dfma__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dfma__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dfma__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fma64lite_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `DFMA` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/dfma.md`](../../sm90/instr/dfma.md) (`Evidence: sm90-silicon`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
