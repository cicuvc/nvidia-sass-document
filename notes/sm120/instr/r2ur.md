# R2UR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`R2UR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x2ca`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**GPR → uniform register, with a nonconformity mask:** `R2UR [Pu,] URd, Ra` moves one per-lane GPR
into a uniform register by capturing the value of the **first active lane**
([`sm90/instr/r2ur.md`](../../sm90/instr/r2ur.md) § Semantics); producing one uniform value from 32
lanes is why it is coupled and slow, and `Pu[83:81]` is the optional destination predicate (`PT`).

4 CLASS over one opcode `0x2ca`: `r2ur__noOR`/`r2ur__OR` (`OR` at [84]) plus the sm_120-only
`r2ur_nonconformity__*` pair adding `nonconformity`[87:86] = FILL (1) / BROADCAST (2).  `URd` is
8-bit at [23:16] (6-bit on sm_90), `Ra` at [31:24], `src_rel_sb`/`dst_wr_sb` pinned `*7`,
`MIN_WAIT_NEEDED` 0 — nothing scoreboards the result, so consumers pad statically.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the capture is the first active lane: a full warp yields lane 0's
  value, `@P0` with lanes 8..31 active lane 8's (9), `@!P0` (lanes 0..7) lane 0's
  ([`sm90/instr/r2ur.md`](../../sm90/instr/r2ur.md) § Semantics).
- **RTX 5090** — `.OR`, `.FILL`, `.BROADCAST` and `.OR.FILL` are **not** reductions: all behave
  identically to the plain form on uniform and divergent sources and full or partial masks; the
  real cross-lane OR is `REDUX.OR` (control probe `OR(1..32) = 0x3F`).
- **RTX 5090** — `Pu` is a per-lane, write-1-only "differs from the captured value" mask: a
  divergent source with `P0` preset 0 gives `Pu = (0, 1×31)` (the elected lane keeps its bit),
  preset 1 gives `1×32`, and `(laneid&8) ? 0xAA : 0x55` gives `0×8, 1×8, 0×8, 1×8`; a uniform
  readback collapses it to the elected lane's bit, so it must be read per-lane (`P2R` + store).
- **RTX 5090** — the `Pu` RAW path needs static padding: `WAIT1..3_END_GROUP` is stale,
  `WAIT4`/`WAIT5_END_GROUP` is correct at zero filler, `usched=0` (`OFF_DECK_DRAIN`) always
  correct, the `yield`/`trans` flavours change nothing, and `usched=16` is rejected as illegal.
- **RTX 5090** — the GPR source is collected **early** while `URd` takes the slow coupled path:
  latency-table gaps of 6 for `IADD3`/`FADD`/`HADD2` give first reliable fresh gaps of 2, 3 and 3,
  overwriting `Ra` right after `R2UR` leaves the old value in every run, and the UR result takes
  the full 13–15 cycles ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed GPR producers
  forward into the R2UR entrance).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/r2ur.md`](../../sm90/instr/r2ur.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90, CUDA 13.1 — libcublasLt.so), § sm_120 encodings (assembler-verified, RTX 5090) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `R2UR` 11× |
| architecture note | [`sm90/arch/pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) | mentions `R2UR` 11× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `R2UR` 7× |
| decoder | [`tools/decode_r2ur.py`](../../../tools/decode_r2ur.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_fixed_r2ur_forward.py`](../../../tests/asm_construct/probe_fixed_r2ur_forward.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_r2ur_pu.py`](../../../tests/asm_construct/probe_r2ur_pu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_r2ur.py`](../../../tests/asm_construct/test_r2ur.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_perwarp_desc.py`](../../../tests/asm_construct/probe_hgmma_perwarp_desc.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `r2ur__OR` | `0x2ca` | `[/OR] :Pu :URd :Ra` |
| `r2ur__noOR` | `0x2ca` | `:Pu :URd :Ra` |
| `r2ur_nonconformity__OR` | `0x2ca` | `[/OR] [/nonconformity] :Pu :URd :Ra` |
| `r2ur_nonconformity__noOR` | `0x2ca` | `[/nonconformity] :Pu :URd :Ra` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@R2UR` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`r2ur__OR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [84:84] | `clear` | 1 | *OR |
| [87:86] | `nonconformity` | 2 | 0 |
| [83:81] | `Pu` | 3 | `Pu` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `r2ur__OR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `r2ur__OR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2ur__OR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2ur__OR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `r2ur__noOR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `r2ur__noOR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2ur__noOR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2ur__noOR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `r2ur_nonconformity__OR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `r2ur_nonconformity__OR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2ur_nonconformity__OR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2ur_nonconformity__OR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `r2ur_nonconformity__noOR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `r2ur_nonconformity__noOR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2ur_nonconformity__noOR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2ur_nonconformity__noOR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `verified on silicon`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
