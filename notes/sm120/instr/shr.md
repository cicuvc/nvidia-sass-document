# SHR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SHR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x219`, `0x819`, `0x1c19`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Plain right shift:** `SHR` is an `*(ALT)*` class of the `SHF` opcode family with the funnel wiring fixed
([`sm90/instr/shr.md`](../../sm90/instr/shr.md) § Encoding).

- Direction bit [76] is fixed to 1 (`.R`) and half-select bit [80] to 1 (`HI`); the class remaps its `Ra`
  source into the funnel-high field [71:64] and fixes the low funnel half [31:24] to `*255` (RZ).  So
  `SHR Rd, Ra, amount` is the `SHF.R.<fmt>.HI Rd, RZ, amount, Ra` decode — the shifted value sits in the
  high half, which is the form ptxas emits for `v >> k` and `sign(v)`.
- `fmt` is `/FMT_S32_U32` with `S32` as the dump's default (arithmetic right shift), and `U32` for logical
  right shift.  `cw` bit [75] (`.C` default / `.W`) selects clamp-at-32 vs wrap-mod-32: `.S32.C` fills with
  the sign bit for `amt >= 31`, `.U32.C` returns `0` for `amt >= 32`, and `.W` uses `amt & 31`.

The sm_120 dump has 3 CLASS — `shr__RRR_RRR` (`0x219`), `shr__RIR_RIR` (`0x819`, amount immediate) and
`shr__RUR_RUR` (`0x1c19`, amount in a UR).  There is no `RRU`/`RRuI` shape (SHR has no funnel-high operand
to immediatise), and the sm_90 constant-bank classes `RCR` (`0xa19`) and `RCxR` (`0x1a19`) are **absent**
from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — functional verification of `SHR` (`.S32.C`), `SHR.W` (`.S32.W`),
  `SHR.U32` (`.U32.C`), and `SHR.U32.W` across shift amounts `0, 1, 4, 31, 32, 33, 40, 64` on
  `0x80000005` confirms arithmetic vs logical right shift and `.C` clamp-at-32 vs `.W` wrap-mod-32
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — `SHR` is in the exhaustively measured ALU-Heavy catalog: gap 2 into an
  ALU-Heavy consumer, 3 fine / 4 safe into both an ALU-Lite and an FMA-Lite consumer
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the ALU-Heavy leaf it shares runs about 0.5 inst/clock with an admission window of about 12
  outstanding operations per subcore ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)
  § Scalar family admission; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous
  depths); `SHR`'s own admission window is not separately profiled.

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a19`, `0xa19`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/shr.md`](../../sm90/instr/shr.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `SHR` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `SHR` 3× |
| architecture note | [`sm100/instr/shr.md`](../../sm100/instr/shr.md) | mentions `SHR` 2× |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_cbu_topology.py`](../../../tests/asm_construct/probe_cbu_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_mio_interaction.py`](../../../tests/asm_construct/probe_hgmma_mio_interaction.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `shr__RIR_RIR` *(ALT)* | `0x819` | `/CWMode("C"):cw /FMT_S32_U32("S32"):fmt :Rd :Ra *:Sb` |
| `shr__RRR_RRR` *(ALT)* | `0x219` | `/CWMode("C"):cw /FMT_S32_U32("S32"):fmt :Rd :Ra :Rb` |
| `shr__RUR_RUR` *(ALT)* | `0x1c19` | `/CWMode("C"):cw /FMT_S32_U32("S32"):fmt :Rd :Ra :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@SHF_Imm_Rc`, ``SIDL_NAMES@SHF_Rb_Rc`, ``SIDL_NAMES@SHF_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`shr__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:76] | `memdesc` | 1 | *1 |
| [75:75] | `sz` | 1 | `cw` |
| [74:73] | `space` | 2 | `fmt` |
| [80:80] | `ftz` | 1 | *1 |
| [23:16] | `Rd` | 8 | `Rd` |
| [71:64] | `Ra_URc` | 8 | `Ra` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [31:24] | `Ra` | 8 | *255 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_6(batch_t,usched_info,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `shr__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `shr__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shr__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shr__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `shr__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shr__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `shr__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shr__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shr__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shr__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `shr__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shr__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `shr__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shr__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shr__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `shr__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_c |
| `shr__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `SHR` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/shr.md`](../../sm90/instr/shr.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
