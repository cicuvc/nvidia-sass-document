# IMUL32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IMUL32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x824`, `0x825`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Multiply by a 32-bit immediate:** `Rd = Ra × Sb`, with the full 32-bit `Sb` occupying bits [63:32]
([`sm90/instr/imul32i.md`](../../sm90/instr/imul32i.md) § Variants).

- **LO** (`imul32i_lo__RsIR_RIR`, `0x824`) — `Rd = low32(Ra × Sb)`, `IDEST_SIZE` 32.
- **WIDE** (`imul32i_wide__RsIR_RIR`, `0x825`) — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Sb)`, `Pu` = carry, `Rd`
  even-aligned (`MISALIGNED_REG_ERROR`), `IDEST_SIZE` 64.

`fmt` (bit [73]) selects U32/S32 with `S32` as the dump's default.  Both CLASSes are `*(ALT)*` entries of
the IMAD immediate family, so they carry no addend: there is no register-multiplier, UR or constant-bank
shape, no HI mode and no `.X` overlay.  This is the one mnemonic of the multiply group whose sm_120 shape
and opcode pair are **identical** to the sm_90 dump — 2 CLASS, `0x824` / `0x825`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMUL32I` executes on the FMA-Heavy leaf, not the `fmalighter_pipe` the
  dump names: it is listed with `IMAD`/`IMUL` in the leaf-counter scan that adds +128 FMA-Heavy operations
  per 128-instruction stream ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA
  Heavy subpipe of physical Shared FMA Heavy).
- **RTX 5090** — LO forwarding: final value at gap 2 for ALU Lite, FMA Lite and FMA Heavy, 3 fine / 4
  coarse for ALU Heavy.  The malformed-schedule ALU-Heavy observation at gap 2 is `Ra` exactly
  (`0x1fc00000` in that run), not the product ([`../fmaheavy_latency.md`](../fmaheavy_latency.md)
  § Ordinary 32-bit result).
- **RTX 5090** — WIDE halves split: the low 32 bits are visible at 1 for ALU Lite/FMA Lite/FMA Heavy (ALU
  Heavy final at 2, `Ra` at 1), the high 32 bits at 2 and 3 fine / 4 coarse for ALU Heavy
  ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § HI/WIDE GPR outputs).
- **RTX 5090** — the WIDE `Pu` carry reaches an ALU-Lite selector and `P2R` at 3 fine / 4 safe, and an
  effective guard or CBU branch at 7 fine / 12 safe ([`../fmaheavy_latency.md`](../fmaheavy_latency.md)
  § `Pu` predicate output).
- **Not measured**: a sustained (all issue phases) `IMUL32I.WIDE` dependency — the WIDE high half into the
  next wide operation is still an open next step of the issue-to-use study
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步), and no
  arithmetic battery exercises the immediate form's value semantics on silicon.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/imul32i.md`](../../sm90/instr/imul32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm100/instr/imul32i.md`](../../sm100/instr/imul32i.md) | mentions `IMUL32I` 2× |
| architecture note | [`sm103/instr/imul32i.md`](../../sm103/instr/imul32i.md) | mentions `IMUL32I` 2× |
| architecture note | [`sm107/instr/imul32i.md`](../../sm107/instr/imul32i.md) | mentions `IMUL32I` 2× |
| test / probe | [`tests/asm_construct/probe_fmaheavy_latency.py`](../../../tests/asm_construct/probe_fmaheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `imul32i_lo__RsIR_RIR` *(ALT)* | `0x824` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra *:Sb` |
| `imul32i_wide__RsIR_RIR` *(ALT)* | `0x825` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IMAD_Imm_Rc`, ``SIDL_NAMES@IMAD_WIDE_Imm_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`imul32i_lo__RsIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | *7 |
| [31:24] | `Ra` | 8 | `Ra` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `imul32i_lo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul32i_lo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul32i_lo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul32i_lo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imul32i_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imul32i_wide__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imul32i_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imul32i_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imul32i_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `IMUL32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/imul32i.md`](../../sm90/instr/imul32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
