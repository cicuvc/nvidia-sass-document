# MOV32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MOV32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x802`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Source-less 32-bit immediate move:** `Rd = imm32`.  The single CLASS is the ALT `mov32i_` (`0x802`), shaped
identically on the sm_90 and sm_120 dumps: a 32-bit `Sb` at [63:32], **no source register at all** (`ISRC_A`/
`ISRC_C` are non-existent operands), the `PixMaskU04` write mask at [75:72] defaulting to 15, and `ftz` [80] /
`spin` [88] pinned to 0.  With no operand read there is no source-side RAW edge; the only dependency it exposes is
the distributed guard, which is why its guard timing differs from every other ALU-Lite op (below).  The dump's
`MIN_WAIT_NEEDED` is 0.

`ptxas` uses it for every 32-bit constant materialisation; the 64-bit pair move is a different mnemonic on this
part (the `mov_imm64_` CLASS under `MOV`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA Heavy, in the
  same `int_pipe` group as `MOV`, `MOV64IUR`, `FMNMX` and `SEL`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — admission: `MOV32I` is in the **5**-credit homogeneous class with `IADD32I`, `MOV64IUR`, `FMNMX`,
  `FSEL`, `FSET`, `FSETP`, `IMNMX`, `ISETP`, `VIMNMX` and `VIADD` (shallow curve `47,48,49,50,51,52,54,56,…`,
  transition after N=5), not the ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — its guard is the slow case: after a `PLOP3` recurrence `@P0 MOV32I` first executes correctly at
  nominal gap **12**, while `@P0 IADD`/`IADD3`/`FADD`/`HADD2` need only 5; the 12 was re-measured with an
  independent accumulator plus 12 idle cycles, so it is not a marker-forwarding artefact
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate 持续 issue-to-use).  The
  ALU-Lite sweep agrees for `FSETP`/`ISETP`/`IADD`-`Pu` producers: 7 fine / **12 coarse** for the guard, against 3
  fine / 4 coarse for a selector operand or a `P2R` predicate read
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — the control word is pinned down: `MOV32I R5, 0xcafebabe` with `trans7` and `wmsk=0xf` encodes hi64
  `0x000fee0000000f00`, from `lo = (imm << 32) | (Rd << 16) | (7 << 12) | 0x802` and
  `hi = (usched << 41) | (7 << 49) | (7 << 46) | (0xF << 8)`
  ([`encoding-addressing.md`](../encoding-addressing.md) § 2. Control word / stall count encoding, § 7. Minimal
  hand-built cubin).
- **Not measured on the sm_120 part**: MOV32I has no row of its own in the ALU-Lite producer bypass matrix (that
  table covers `FMNMX`/`FSEL`/`FSET`/`IMNMX`/`SEL`/`MOV`/`IADD`/`IADD32I`) and no sustained issue-to-use stream, so
  its GPR result latency to a particular consumer leaf is unmeasured.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/mov32i.md`](../../sm90/instr/mov32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm90/arch/wgmma.md`](../../sm90/arch/wgmma.md) | mentions `MOV32I` 6× |
| architecture note | [`sm90/arch/register_bandwidth.md`](../../sm90/arch/register_bandwidth.md) | mentions `MOV32I` 5× |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `MOV32I` 4× |
| test / probe | [`tests/asm_construct/mbarrier_builtins_sm120.sass`](../../../tests/asm_construct/mbarrier_builtins_sm120.sass) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `mov32i_` *(ALT)* | `0x802` | `:Rd *:Sb *:PixMaskU04` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@MOV_Imm` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`mov32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | *0 |
| [88:88] | `spin` | 1 | *0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [75:72] | `wmsk` | 4 | `PixMaskU04` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `mov32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `MOV32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/mov32i.md`](../../sm90/instr/mov32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
