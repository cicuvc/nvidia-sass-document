# MOV64IUR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MOV64IUR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x554`, `0x1f54`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**64-bit move into a GPR pair:** `Rd:Rd+1 = Sb` (immediate CLASS `0x554`; `Sb` is the 64 bits at [87:24] and
`spin` [88] is pinned 0) or `Rd:Rd+1 = URb:URb+1` (uniform CLASS `0x1f54`).  Both have `IDEST_SIZE = 64`
and `ISRC_B_SIZE = 64`; the dump flags a misaligned `Rd` (`MISALIGNED_REG_ERROR`), i.e. the destination must
be an aligned 64-bit pair, and an out-of-range `URb` for the uniform form, whose label is
`ILABEL_URb_SIZE = 64`.  It is `INST_TYPE_COUPLED_MATH` on `int_pipe` with `src_rel_sb` and `dst_wr_sb`
pinned `*7` and `MIN_WAIT_NEEDED = 0` — a fixed-latency, unscored move, the 64-bit sibling of `MOV32I`.
The same two CLASSes with the same opcodes and the same property table are in the sm_107 dump
([`sm107/instr/mov64iur.md`](../../sm107/instr/mov64iur.md) § Variants, § Properties).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the executing leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA
  Heavy, listed with `MOV`, `MOV32I`, `FMNMX`, `SEL`, … : the `int_pipe` family label is the spec family, not
  the physical leaf ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite).
- **RTX 5090** — admission: `MOV64IUR` is in the **5**-credit homogeneous ALU-Lite class with `IADD32I`,
  `MOV32I`, `FMNMX`, `FSEL`, `FSET`, `FSETP`, `IMNMX`, `ISETP`, `VIMNMX` and `VIADD` — shallow curve
  `47,48,49,50,51,52,54,56,…`, transition after N=5 — not the ~3-credit register `IADD`/`MOV`/`SEL` class;
  the probe drives it as `@P6 MOV64IUR {RZ,RZ}, 0x12345678`
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths,
  [`probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py)).
- **Not measured on the sm_120 part** — there is no `MOV64IUR` row in the ALU-Lite producer bypass matrix and
  no sustained issue-to-use stream for it; the nearest measured ALU-Lite transport edge is plain `MOV`:
  gap 2 to a `MOV` or `FADD` consumer, 3 fine / **4 safe coarse** to `IADD3`
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).

## sm_90 ↔ sm_120

`MOV64IUR` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm107/instr/mov64iur.md`](../../sm107/instr/mov64iur.md) | mentions `MOV64IUR` 2× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `MOV64IUR` 1× |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `MOV64IUR` 1× |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `mov64iur_imm_` | `0x554` | `:Rd *:Sb` |
| `mov64iur_ur_` | `0x1f54` | `:Rd :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@MOV64IUR_Ib`, ``SIDL_NAMES@MOV64IUR_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`mov64iur_imm_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [88:88] | `spin` | 1 | *0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [87:24] | `Sb` | 64 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `mov64iur_imm_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov64iur_imm_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mov64iur_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov64iur_ur_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov64iur_ur_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mov64iur_ur_` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mov64iur_ur_` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `mov64iur_ur_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `MOV64IUR`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
