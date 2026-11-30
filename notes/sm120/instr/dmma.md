# DMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DMMA` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x23f`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP64 tensor-core matrix multiply-accumulate:** `D = A × B + C` over IEEE double-precision
elements, i.e. PTX `mma.sync.aligned.m*` for `.f64`.  It is the only tensor instruction on the
`fma64lite_pipe` and carries `VIRTUAL_QUEUE = $VQ_DMMA`
([`sm90/instr/dmma.md`](../../sm90/instr/dmma.md) § Semantics).

- `.size` at [77:76] (`SIZE_DMMA`): 0 = `884` (alias of `8x8x4`), 1 = `16x8x4`, 2 = `16x8x8`,
  3 = `16x8x16`.
- `.rnd` at [79:78] shares the FP64 `Round1` enum: RN (default), RM, RP, RZ.
- Negate and absolute are available on **all three** operands — `Ra` [72]/[73], `Rb`
  [63]/[62], `Rc` [75]/[74]; HMMA offers negate on Ra/Rb only and no absolute value at all,
  and `UPp` [90:87] is the uniform guard predicate.
- `.reuse` is legal on Ra/Rb only for `8x8x4`/`16x8x4`; it is disallowed for `16x8x8` and
  `16x8x16`, where the fragments grow to 512-bit Ra / 256-bit Rb.
- Register groups grow with K: `8x8x4` = 4/4/8 registers (Ra/Rb/Rd), `16x8x16` =
  26 (align 16) / 14 (align 8) / 12 (align 8).
- No sparse or ROW/COL variants exist ([`sm90/instr/dmma.md`](../../sm90/instr/dmma.md) § Modifiers, § Operand register sizes).

The dumped sm_120 encoding is the same single CLASS `0x23f` as the sm_90 dump, but sm_120 types
it `INST_TYPE_DECOUPLED_RD_WR_SCBD` with `IDEST_SIZE = 128`, `ISRC_A/B = 64`, `ISRC_C = 128`
and `MIN_WAIT_NEEDED = 1` (this note's *Properties* table) — a scoreboarded result, unlike the
coupled-emulatable type the sm_90 note gives.

## Measured behaviour

- **No DMMA measurement exists** on either host.  DMMA is deliberately outside the exhaustive
  sm_120 scalar-math leaf scan (which covers `int_pipe`, `fmalighter_pipe`, `fp16_pipe` and
  `fma64lite_pipe` mnemonics but excludes the tensor instructions `HMMA`, `IMMA`, `DMMA`,
  `MXQMMA`, `OMMA`, `QMMA`, `MOVM`)
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method).
- The pipe-level fact that does apply, on **RTX 5090 (GB202, sm_120)**: the `fp64` NCU counter
  is fed by exactly CLMAD, DADD, DFMA, DMUL and DSETP, and the FP64 redirect/admission model is
  written for `DADD/DMUL/DFMA/DSETP/CLMAD` — DMMA is named in neither, so whether it shares the
  one-per-SM FP64 service or the 7-credit redirect window is untested
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe,
  [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Conclusion).
- **Not measured** on any host: which of the four sizes execute at what occupancy, the reuse
  restriction behaviour, and the `UPp` guard.  The only evidence in the repo is the encoding
  and the emulation/redirect type from the dumps.
- **RTX 5090 (GB202, sm_120)** — `DMMA.884` (`1.0 * 2.0, K=4`) executes on GB202 silicon and produces exact `(8.0, 8.0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/dmma.md`](../../sm90/instr/dmma.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`sm90/arch/scoreboards.md`](../../sm90/arch/scoreboards.md) | mentions `DMMA` 3× |
| architecture note | [`sm100/instr/dmma.md`](../../sm100/instr/dmma.md) | mentions `DMMA` 2× |
| architecture note | [`sm103/instr/dmma.md`](../../sm103/instr/dmma.md) | mentions `DMMA` 2× |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `dmma_` | `0x23f` | `[/size] /Round1("RN"):rnd :Rd [-] [||] :Ra [-] [||] :Rb [-] [||] :Rc [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `128` |
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rb_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `128` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `128` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@DMMA_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_DMMA` |

## Encoding

Bit map of the first layout (`dmma_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `size` |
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
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `dmma_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid size field value |
| `dmma_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `dmma_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `dmma_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dmma_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dmma_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `dmma_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `dmma_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dmma_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dmma_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fma64lite_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
