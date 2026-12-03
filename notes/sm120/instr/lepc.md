# LEPC — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LEPC` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x34e`, `0x94e`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Load effective PC:** writes the current instruction address into an even-aligned 64-bit GPR
pair `Rd:Rd+1` (`IDEST_SIZE = 64`, `Rd < R254`).  Two forms: `LEPC Rd` (opcode `0x34e`) writes
the plain PC, and `LEPC Rd, sImm58` (opcode `0x94e`) writes a PC-relative target, printed
resolved as `target = (instr_addr + 16) + sImm58` — next-instruction-relative, so the printed
operand is an absolute address, not the raw offset.  The `lepc_rel_` ALT CLASS shares opcode
`0x94e` and its bits, differing only in the `.REL` relocation modifier.  Both forms pin
`src_rel_sb`/`dst_wr_sb` to 7: `int_pipe`, fixed latency, no variable scoreboard.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `LEPC Rd` returns the address of the LEPC instruction itself,
  for *both* the `0x34e` RRR and the `0x94e` PC+imm form (a single base `0x07167500` was
  consistent across the encodings), and `ULEPC URd` likewise returns the uniform PC
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Verified: LEPC is the correct PC base for
  indirect branches (SM120)).
- **RTX 5090** — LEPC + `JMX`/`JMXU` is the working jump-table idiom: `JMX` takes
  `target = register + off`, so the LEPC value is the correct base.  `TRAP_RETURN_PC` is *not*
  usable for this (unreliable across divergence)
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Verified: LEPC is the correct PC base…).
- **sm_90 capture (PTXAS printf lowering, CUDA 13.1)** — `CALL.ABS.NOINC` does not push a return
  address, so ptxas materialises it explicitly: `LEPC R20, 0x130` followed by
  `CALL.ABS.NOINC R8`, with the raw `sImm58 = 0x10` (one instruction, spanning the CALL) and
  `0x110 + 0x10 + 0x10 = 0x130`
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Semantics (verified)).
- **Open**: the RRR form was never observed in sm_90 compiler output (BRX/CALL are
  self-relative there), and the `sImm58` operand has only been captured as a resolved target,
  never as a raw offset or `.REL` spelling.

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Verified encodings (sm_90, CUDA 13.1), § Verified: LEPC is the correct PC base for indirect branches (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `LEPC` 11× |
| architecture note | [`DEVICE_PRINT.md`](../../DEVICE_PRINT.md) | mentions `LEPC` 3× |
| architecture note | [`sm100/instr/lepc.md`](../../sm100/instr/lepc.md) | mentions `LEPC` 3× |
| decoder | [`tools/decode_lepc.py`](../../../tools/decode_lepc.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_ulepc.py`](../../../tools/decode_ulepc.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ulepc.py`](../../../tests/asm_construct/test_ulepc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_atexit_pc.py`](../../../tests/asm_construct/probe_atexit_pc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_icache_alias.py`](../../../tests/asm_construct/probe_icache_alias.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_icache_replacement.py`](../../../tests/asm_construct/probe_icache_replacement.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `lepc__RRR` | `0x34e` | `:Rd` |
| `lepc__R_I_R` | `0x94e` | `:Rd RSImm(58)*:sImm58` |
| `lepc_rel_` *(ALT)* | `0x94e` | `:Rd *:sImm58 [/rel]` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@LEPC`, ``SIDL_NAMES@LEPC_Ib` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`lepc__RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `lepc__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lepc__RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `lepc__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `lepc__R_I_R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lepc__R_I_R` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `lepc__R_I_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `lepc_rel_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `lepc_rel_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `lepc_rel_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `Verified on sm_120 (RTX 5090`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
