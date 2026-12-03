# IDE — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IDE` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x951`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer-dot-product control op with no data registers.**  Its only source is the 16-bit
immediate `Sb` at [47:32], and the dump constrains that to the single magic value **3088**; the
one CLASS also carries an `IDEAction` bit at [84] (`EN`=0, `DI`=1, the default spelling).  With
`ISRC_B_SIZE = 16` and `IDEST_SIZE = 0` the instruction writes nothing and reads no register,
so it has no PTX equivalent and ptxas never emits it
([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Semantics, § Spec behaviour).

It sits next to `IDP.2A` in the pipeline model: the 2A pair splits a four-element dot product
across an internal carry/expansion state, and the IDE-controlled state machine is what manages
that carry — the same role the `IMAD.X`/`IMAD.HI` carry chain plays through predicates
([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Relationship to IDP).  The dump shape is
identical in the sm_90 and sm_120 dumps (*sm_90 ↔ sm_120* below), and the sm_120 dump gives it
`MASK_INSTR_PREDICATE` with the guard-predicate fields of an ordinary compute instruction.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `Sb` is hardware-locked to `0x0C10` (3088): patching any other
  value into [47:32] faults `715` (ILLEGAL_INSTRUCTION), so the dump's `Sb == 3088` condition is
  a real hardware rejection and matches the assembler's assemble-time check
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **RTX 5090** — the action bit [84] has no observable effect: `IDE.EN`, `IDE.DI` and plain
  `IDE` are indistinguishable, and inserting them between `IDP.2A.LO` and `IDP.2A.HI` does not
  change the dot-product chain ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified:
  silicon-verified (SM120)).
- **RTX 5090** — it runs legally as a guardable compute-pipe slot with no registers and no
  observable data effect.  The dump's latency file places it in `CoupledDispOverlapWithMathOps`
  with `NOP`, `CS2R`, `LEPC`, `RPCMOV`, `PMTRIG` and `DEPBAR` — the control/sync class that can
  overlap a math instruction in the coupled dispatch — and the FUNIT control word carries a
  dedicated `NencIDE` field that the scheduler decodes
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **RTX 5090 (toolchain corpus)** — ptxas never emits it: 0 occurrences across
  cublas/cusparse/cudnn/cudart dumps and aggressive dp4a/dp2a compile probes
  ([`sm90/instr/ide.md`](../../sm90/instr/ide.md) § Verified: silicon-verified (SM120)).
- **Not measured on the sm_120 part**: no latency, throughput or admission figure exists for
  `IDE`; it is excluded from the GB202 scalar-math catalogue as a non-arithmetic fixed-pipe
  helper ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ide.md`](../../sm90/instr/ide.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Spec behaviour, § Verified: silicon-verified (SM120) — a dual-issue scheduler control op — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/instr/ide.md`](../../sm100/instr/ide.md) | mentions `IDE` 2× |
| architecture note | [`sm70/instr/ide.md`](../../sm70/instr/ide.md) | mentions `IDE` 2× |
| architecture note | [`sm75/instr/ide.md`](../../sm75/instr/ide.md) | mentions `IDE` 2× |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ide_` | `0x951` | `/IDEAction("DI"):action *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `16` |
| `MASK_INSTR_PREDICATE` | `(1)` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `5` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ide_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [84:84] | `clear` | 1 | `action` |
| [47:32] | `Sb` | 16 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ide_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid Sb field value |
| `ide_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
