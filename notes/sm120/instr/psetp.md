# PSETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`PSETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x81c`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Predicate-set-predicate: predicate logic of predicates alone.**  `psetp_` combines three
input predicates `Pp`, `Pq`, `Pr` — each with `!` inversion — using two boolean ops
(`/bop0`, `/bop1`, each `AND`/`OR`/`XOR`) and writes `Pu` and `Pv`.  `psetp_simple_` drops the
second op and the `Pv` output (only `Pu`, `Pp`, `Pq`); `psetp_uniform_` takes its third input
from a uniform predicate `UPr` [70:68] instead of a regular one.  There is neither a register
source nor a register destination — `ISRC_*_SIZE` and `IDEST_SIZE` are all 0 — so the dump's
only data field is the 16-bit `lop` at [76:72]+[66:64]+[23:16], filled from
`TABLES_op_4(bop0, bop1, Pp@not, Pq@not, Pr@not)`.  The dump does not spell the nesting of the
two ops; no measured note establishes it either, so read the emitted `lop` value rather than
assuming a left-to-right form.

The dumped sm120 form is the same 3 CLASS as sm_90 over the single opcode `0x81c`
(`psetp_`, `psetp_simple_`, `psetp_uniform_`) and the two dumps' shapes/opcodes are
**identical** (*sm_90 ↔ sm_120*), so the sm_90 encoding tables apply unchanged
([`sm90/instr/psetp.md`](../../sm90/instr/psetp.md)).  Its `SIDL_NAME` is `SIDL_NAMES@PLOP3_0`
— the encoder treats it as the 0-register form of the same predicate-logic hardware.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `PSETP` on **ALU Heavy** (with
  `P2R`/`R2P`/`PLOP3`), while the compare-and-set predicate producers `FSETP`/`ISETP` are
  ALU Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite
  hierarchy).
- **RTX 5090** — as an arithmetic ALU-Heavy predicate producer: gap 2 into the ALU-Heavy
  `P2R` predicate-file read (the local loopback), 3 fine / 4 coarse into an ALU-Lite selector,
  and 7 fine / 12 coarse into an instruction guard or a CBU branch
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — no semantic battery exercises the `bop0`/`bop1` combinations themselves: the
  measured facts are the class-level predicate timings, shared with `IADD3.Pu`, `PLOP3` and
  `HSETP2` ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/psetp.md`](../../sm90/instr/psetp.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `PSETP` 3× |
| architecture note | [`sm100/instr/psetp.md`](../../sm100/instr/psetp.md) | mentions `PSETP` 2× |
| architecture note | [`sm103/instr/psetp.md`](../../sm103/instr/psetp.md) | mentions `PSETP` 2× |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `psetp_` *(ALT)* | `0x81c` | `[/bop0] [/bop1] :Pu :Pv [!]:Pp [!]:Pq [!]:Pr` |
| `psetp_simple_` *(ALT)* | `0x81c` | `[/bop0] :Pu [!]:Pp [!]:Pq` |
| `psetp_uniform_` *(ALT)* | `0x81c` | `[/bop0] [/bop1] :Pu :Pv [!]:Pp [!]:Pq [!]:UPr` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@PLOP3_0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`psetp_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [89:87] | `Pp` | 3 | `Pp` |
| [79:77] | `Pq` | 3 | `Pq` |
| [70:68] | `Pr` | 3 | `Pr` |
| [67:67] | `UP` | 1 | 0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |
| [76:72]+[66:64]+[23:16] | `lop` | 16 | TABLES_op_4(bop0,bop1,Pp@not,Pq@not,Pr@not) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `psetp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `psetp_simple_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `psetp_uniform_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `PSETP` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/psetp.md`](../../sm90/instr/psetp.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
