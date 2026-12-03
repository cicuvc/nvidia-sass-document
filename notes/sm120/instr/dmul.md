# DMUL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DMUL` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x228`, `0x828`, `0x1c28`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP64 multiply:** `Rd = (±|Ra|) * (±|Rb|)` on 64-bit register pairs (even-aligned, ≠R254),
same structural family as FMUL (F32) and HMUL2 (F16).  `.rnd` is a plain 2-bit field at
[79:78] — RN=0 (hidden), RM=1, RP=2, RZ=3 — identical to DADD/DFMA, and it lives in Hi64.
Negate [72] and absolute [73] apply to `Ra`, negate [63] / absolute [62] to `Rb`.  No FTZ:
FP64 keeps denormals ([`sm90/instr/dmul.md`](../../sm90/instr/dmul.md) § Modifiers / fields).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x228, `RUR` 0x1c28 (uniform `URb`) and
`RsIR` 0x828 (FP64 immediate — high 32 bits at [63:32], low 32 bits implied 0).  The sm_90
`RCR`/`RCxR` const-bank forms have no sm120 CLASS, and the sm120 dump types the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` with `$VQ_FP64` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DMUL sits on the same redirectable FP64 path as DADD: the
  isolated unsafe-schedule sweep makes the value fresh at nominal gap **16** in the fine
  stall-1 NOP stream, stale through 40 in the coarse few-NOP layout, permanently fresh from
  48, and low/high halves always agree
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — the tested gaps were 8, 12, 16, 20, 24, 28, 32, 40, 48, 56, 64; the 16 is an
  observation after an empty redirect path, not an arithmetic pipeline latency, so it must
  not enter a fixed-latency bypass table
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).
- **RTX 5090** — DMUL contributes exactly +128 to the `fp64` NCU counter and nothing to the
  other leaves, i.e. it executes on the shared FP64 domain
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **RTX 5090** — that domain is 7 usable redirect/admission credits per subcore, at most 4
  consecutive fast admissions from one warp, drained by one FP64 server per SM at about 18--19
  clocks/op; correct execution waits the producer's write scoreboard
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **H100 (GH100, sm_90)** — on the Hopper part DADD/DMUL/DFMA form one producer class: fine
  gap 4 / coarse 7 to int, fma and fp64 consumers, with identical lo and hi halves
  ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § fma64lite (DADD/DMUL/DFMA/CLMAD)).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump) and the
  `.reuse` hint.  The gap rows above come from
  [`probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) in its `--isolated`
  mode, one producer per fresh context — not from a DMUL-specific functional test.

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RC`, `RCxR_RCx`.

sm_90-only encodings: `0x1a28`, `0xa28`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/dmul.md`](../../sm90/instr/dmul.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90, CUDA 13.1 — full lo64 + hi64) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `DMUL` 4× |
| architecture note | [`sm100/instr/dmul.md`](../../sm100/instr/dmul.md) | mentions `DMUL` 2× |
| architecture note | [`sm103/instr/dmul.md`](../../sm103/instr/dmul.md) | mentions `DMUL` 2× |
| decoder | [`tools/decode_dmul.py`](../../../tools/decode_dmul.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `dmul__RRR_RR` | `0x228` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rb` |
| `dmul__RUR_RU` | `0x1c28` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :URb` |
| `dmul__RsIR_RI` | `0x828` | `/Round1("RN"):rnd :Rd [-] [||] :Ra :Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rb_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@DMUL_Imm`, ``SIDL_NAMES@DMUL_Rb`, ``SIDL_NAMES@DMUL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FP64` |

## Encoding

Bit map of the first layout (`dmul__RRR_RR`); the other CLASSes differ in their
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
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `dmul__RRR_RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dmul__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dmul__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dmul__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dmul__RRR_RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `dmul__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `dmul__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dmul__RUR_RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dmul__RUR_RU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dmul__RUR_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dmul__RUR_RU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dmul__RUR_RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `dmul__RUR_RU` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `dmul__RUR_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dmul__RsIR_RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dmul__RsIR_RI` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dmul__RsIR_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dmul__RsIR_RI` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dmul__RsIR_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fma64lite_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
