# ULEPC — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ULEPC` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x13ce`, `0x19ce`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform load-effective PC:** writes the address of the `ULEPC` instruction itself into an
even-aligned 64-bit uniform pair `{URd,URd+1}` (PC-only form), or
`(instr_addr + 16) + sImm58` in the immediate form — next-instruction-relative, which is why
a `#label(target)` operand resolves to `target - next_pc` and comes out as the target's
address.  It is the uniform-datapath sibling of [`LEPC`](../../sm90/instr/lepc.md)
([`sm90/instr/ulepc.md`](../../sm90/instr/ulepc.md) § Semantics (verified on sm_120)).
`IDEST_SIZE` is 64, the destination is `URd` [23:16], the guard is a uniform predicate
(`Pg`/`Pg_not` [14:12]/[15]), and the immediate is a 58-bit signed PC offset (placed at
[81:24]).

3 CLASS over two opcodes: `0x13ce` (PC only), `0x19ce` (`RSImm(58)`, plus the relocatable
`ulepc_rel_` alternate with `/rel`).  Every CLASS raises `MISALIGNED_REG_ERROR` for an odd
`URd` and `OOR_REG_ERROR` past the URF.  Explicit register-group syntax is required
(`ULEPC {UR16,UR17}`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the PC-only form returns the instruction's own address:
  with the GPR twin `LEPC {Rd,Rd+1}` placed one instruction later, both return their own
  addresses and the two values differ by exactly `0x10`
  ([`sm90/instr/ulepc.md`](../../sm90/instr/ulepc.md) § Semantics (verified on sm_120),
  [`test_ulepc.py`](../../../tests/asm_construct/test_ulepc.py) header).
- **RTX 5090** — the immediate form is `(instr_addr + 16) + sImm58`: equal to
  `LEPC Rd, #label(tgt)` for the same label, and for raw immediates (`+0x40`, `-0x10`) the
  arithmetic matches the dump's convention.
- **RTX 5090** — the high word of the 64-bit pair reads 0 for kernel-text addresses (this
  driver maps text below 4 GB).
- **RTX 5090** — the assembler reproduces the four reference vectors
  (`ULEPC {UR4,UR5}` = `0x00000000000473ce`, and the `0x40` / `-0x10` immediates on
  `0x19ce`) and the decoder round-trips them
  ([`tools/decode_ulepc.py`](../../../tools/decode_ulepc.py)).
- **Not measured**: the `.REL` relocatable alternate is linker-only, and diverged warps are
  untested (the PC is warp-uniform by construction).
- **RTX 5090 (GB202, sm_120)** — `ULEPC.REL` verified: returns `next_PC + imm` (`ULEPC.REL +0x40` placed `0x10` after `ULEPC` yields `ULEPC + 0x60`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ulepc.md`](../../sm90/instr/ulepc.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified on sm_120), § Verified encodings (sm_120, RTX 5090 — assembler + GPU) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ulepc.md`](../../sm100/instr/ulepc.md) | mentions `ULEPC` 3× |
| architecture note | [`sm103/instr/ulepc.md`](../../sm103/instr/ulepc.md) | mentions `ULEPC` 3× |
| architecture note | [`sm107/instr/ulepc.md`](../../sm107/instr/ulepc.md) | mentions `ULEPC` 3× |
| decoder | [`tools/decode_ulepc.py`](../../../tools/decode_ulepc.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ulepc.py`](../../../tests/asm_construct/test_ulepc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_brxu_jmxu.py`](../../../tests/asm_construct/probe_brxu_jmxu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_jmx.py`](../../../tests/asm_construct/test_jmx.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ulepc__URURUR` | `0x13ce` | `:URd` |
| `ulepc__UR_I_R` | `0x19ce` | `:URd RSImm(58)*:sImm58` |
| `ulepc_rel_` *(ALT)* | `0x19ce` | `:URd *:sImm58 [/rel]` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@ULEPC`, ``SIDL_NAMES@ULEPC_Ib` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ulepc__URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `URd` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ulepc__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulepc__URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `ulepc__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulepc__UR_I_R` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulepc__UR_I_R` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `ulepc__UR_I_R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulepc_rel_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulepc_rel_` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `ulepc_rel_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
