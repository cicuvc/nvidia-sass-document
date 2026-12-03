# UIADD3.64 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UIADD3.64` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1297`, `0x1897`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**64-bit uniform add over uniform-register pairs:** `{URd,URd+1} = {URa,URa+1} +
{URb,URb+1} + {URc,URc+1}`, with the same two-stage carry convention as `UIADD3` — `UPu` =
carry of the first stage, `UPv` = carry of the second — and the same `[-]`/`[~]` source
modifiers.  Every uniform operand is a pair, so a misaligned `URd`, `URa`, `URb` or `URc`
raises `MISALIGNED_REG_ERROR`, and the destination bound is the pair upper bound rather than
the last UR.  The `.X` overlay adds `UPp`/`UPq` carry-ins.

Four CLASSes over `0x1297` (register middle source) and `0x1897` (immediate middle source),
each plain and `.X`.  The immediate CLASS keeps a 32-bit middle source (`ISRC_B_SIZE` is 32 or
64), widening it into the 64-bit sum.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — no functional reference test covers the `.64` form
  (`test_uiadd3.py` only encodes the 32-bit classes); the measured evidence is that the
  hand-assembled form executes and reaches the same rate
  ([`test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py),
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202)** — pipe level: `UIADD3.64` is one of the 46 forms in the coupled-UDP
  sweep, where 256 independent operations take exactly 261 clocks, so the two-word result
  retains the one-op/clock slope
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **sm_90 (CUDA 13.1 compiler output)** — the `.64` form is never selected for 64-bit uniform
  adds; ptxas instead chains 32-bit `UIADD3` with a `UIADD3.X` carry op
  ([`sm90/instr/uiadd3.md`](../../sm90/instr/uiadd3.md) § Empirical confirmation).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: exact 64-bit three-input addition (`0x1297`) with two-stage carry predicates `UPu`/`UPv` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uiadd3.64.md`](../../sm90/instr/uiadd3.64.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/uiadd3.64.md`](../../sm100/instr/uiadd3.64.md) | mentions `UIADD3.64` 2× |
| architecture note | [`sm103/instr/uiadd3.64.md`](../../sm103/instr/uiadd3.64.md) | mentions `UIADD3.64` 2× |
| architecture note | [`sm107/instr/uiadd3.64.md`](../../sm107/instr/uiadd3.64.md) | mentions `UIADD3.64` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uiadd3_64__URURUR_URURUR` | `0x1297` | `:URd :UPu :UPv [-] :URa [-] :URb [-] :URc` |
| `uiadd3_64__URsIUR_RIR` | `0x1897` | `:URd :UPu :UPv [-] :URa *:Sb [-] :URc` |
| `uiadd3_64_x__URURUR_URURUR` | `0x1297` | `[/X] :URd :UPu :UPv [~] :URa [~] :URb [~] :URc [!]:UPp [!]:UPq` |
| `uiadd3_64_x__URsIUR_RIR` | `0x1897` | `[/X] :URd :UPu :UPv [~] :URa *:Sb [~] :URc [!]:UPp [!]:UPq` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `ISRC_C_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UIADD3_64_Ib`, ``SIDL_NAMES@UIADD3_64_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uiadd3_64__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [31:24] | `Ra` | 8 | `URa` |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [75:75] | `sz` | 1 | URc@negate |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [79:77] | `Pq` | 3 | * 7 |
| [80:80] | `ftz` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uiadd3_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uiadd3_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uiadd3_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uiadd3_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uiadd3_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uiadd3_64__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3_64__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `uiadd3_64__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: URa-nB) |
| `uiadd3_64__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_64__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uiadd3_64__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_64__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uiadd3_64__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_64__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uiadd3_64__URsIUR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3_64_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_64_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uiadd3_64_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_64_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uiadd3_64_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uiadd3_64_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uiadd3_64_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_64_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uiadd3_64_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3_64_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `uiadd3_64_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `uiadd3_64_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_64_x__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uiadd3_64_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_64_x__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uiadd3_64_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_64_x__URsIUR_RIR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uiadd3_64_x__URsIUR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `UIADD3.64` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/uiadd3.64.md`](../../sm90/instr/uiadd3.64.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
