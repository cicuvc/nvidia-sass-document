# DADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DADD` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x229`, `0x429`, `0x1e29`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP64 add:** `Rd = (±|Ra|) + (±|Rc|)`, both addends 64-bit register pairs (`Ra:Ra+1`,
`Rc:Rc+1`, even-aligned, ≠R254).  Each source takes the negate `-` and absolute `||`
modifiers — [72]/[73] on `Ra`, [75]/[74] on `Rc` — and `.rnd` at [79:78] selects RN
(hidden) / RM / RP / RZ.  There is no FTZ modifier: FP64 keeps denormals
([`sm90/instr/dadd.md`](../../sm90/instr/dadd.md) § Semantics (verified)).

The dumped sm_120 encoding has **3 CLASS**: register (`RRR` 0x229), uniform-register B
(`RRU` 0x1e29) and the FP64 immediate (`RRsI` 0x429), which encodes only the high 32 bits of
the double at [63:32] with the low 32 bits implied 0.  The sm_90 `RRC`/`RRCx` const-bank
forms have no sm120 CLASS, and the sm120 dump retypes the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` with `VIRTUAL_QUEUE = $VQ_FP64` (this note's *Properties*
table), where the sm_90 note still records `INST_TYPE_COUPLED_EMULATABLE` /
`$VQ_REDIRECTABLE`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — DADD is not a fixed-latency leaf: it takes the redirectable
  admission path into one SM-shared FP64 backend and its result must be protected by a
  scoreboard.  In the isolated sweep (one producer per fresh context, both result halves
  poisoned, no scoreboard wait) the fine stall-1 NOP stream is fresh at nominal gap **16**,
  while the coarse few-NOP layout stays stale through 40 and is permanently fresh from 48
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — the redirect path exposes **7 usable admission credits per subcore**, at most
  4 consecutive fast admissions from one warp, and a drain of about 18 clocks/op (19 for the
  active DADD control).  A predicated-off DADD burst gives `T(N)` = 5 6 7 8 9 14 15 25 43 61
  for N = 0…9; eight warps on one subcore give seven 6-clock spans and one 11-clock span
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090** — the backend is one per SM: DADD/DFMA measure about 1 inst/16 clocks per SM,
  fed by all four subcores
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **RTX 5090** — DADD adds exactly +128 to the `fp64` NCU counter and to no other leaf, so it
  shares the exposed FP64 execution domain with CLMAD, DFMA, DMUL and DSETP
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **H100 (GH100, sm_90)** — the Hopper part has a private 16-lane FP64 pipe at 2.01 cyc/inst
  whose results reach int/fma/fp64 consumers at fine gap 4 / coarse 7, with identical lo and
  hi halves ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § fma64lite (DADD/DMUL/DFMA/CLMAD)).
- **Not measured** on the sm_120 part: the const-bank forms (absent from the dump) and the
  `.reuse` interaction.  The 16/48 values are favourable issue layouts after an empty
  redirect path, not an architectural latency — correct code waits the write scoreboard
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Simulator consequence).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RRC_RC`, `RRCx_RCx`.

sm_90-only encodings: `0x1629`, `0x629`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/dadd.md`](../../sm90/instr/dadd.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Verified encodings (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `DADD` 15× |
| architecture note | [`sm90/arch/h100_fixed_admission_depth.md`](../../sm90/arch/h100_fixed_admission_depth.md) | mentions `DADD` 11× |
| architecture note | [`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) | mentions `DADD` 7× |
| decoder | [`tools/decode_dadd.py`](../../../tools/decode_dadd.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mio_queue_depth.py`](../../../tests/asm_construct/probe_mio_queue_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `dadd__RRR_RR` | `0x229` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rc` |
| `dadd__RRU_RU` | `0x1e29` | `/Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :URc` |
| `dadd__RRsI_RI` | `0x429` | `/Round1("RN"):rnd :Rd [-] [||] :Ra :Sc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_C_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@DADD_Imm`, ``SIDL_NAMES@DADD_Rc`, ``SIDL_NAMES@DADD_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FP64` |

## Encoding

Bit map of the first layout (`dadd__RRR_RR`); the other CLASSes differ in their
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
| `dadd__RRR_RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dadd__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dadd__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dadd__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dadd__RRR_RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dadd__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dadd__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dadd__RRU_RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dadd__RRU_RU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dadd__RRU_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dadd__RRU_RU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dadd__RRU_RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `dadd__RRU_RU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `dadd__RRU_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dadd__RRsI_RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dadd__RRsI_RI` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dadd__RRsI_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dadd__RRsI_RI` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dadd__RRsI_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
