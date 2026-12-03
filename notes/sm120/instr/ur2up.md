# UR2UP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UR2UP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1884`, `0x1c84`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-register-to-uniform-predicate move** — the reverse direction of `UP2UR`.  The
operand list is `UPR :URa <B3B0 selector> :URb|imm32`: there is no register destination at
all, and the dump reflects that with a non-existent destination operand map and
`IDEST_SIZE 0`, so the state written is the uniform predicate file rather than a UR.
`ur2up_selA` (field [77:76]) is the byte/predicate selector.

Two CLASSes: immediate (`0x1884`) and `URb` second source (`0x1c84`), both reading `URa` in the
`Sa` field with the immediate at `[63:32]`.  The guard is the uniform predicate `UPg` at
[14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing mnemonic-specific is measured: no functional test,
  probe OPS entry or silicon observation records what `UR2UP` writes, and its sm_90-side note
  is dump-derived only ([`sm90/instr/ur2up.md`](../../sm90/instr/ur2up.md)).
- **RTX 5090 (GB202)** — the pipe-level fact that applies: one fully pipelined scalar UDP lane
  per subcore admits one instruction per clock after uniform-RF collection, and the paired
  instruction `UP2UR` — which drives the same `UPR` file from the other direction — measures
  inside that class ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.B0`–`.B3` extract bytes 0–3 of `URa` into `UPR[6:0]` masked by `mask` (`0x55aa3311`, `0x7f → 0x11/0x33/0x2a/0x55`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ur2up.md`](../../sm90/instr/ur2up.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ur2up.md`](../../sm100/instr/ur2up.md) | mentions `UR2UP` 2× |
| architecture note | [`sm103/instr/ur2up.md`](../../sm103/instr/ur2up.md) | mentions `UR2UP` 2× |
| architecture note | [`sm107/instr/ur2up.md`](../../sm107/instr/ur2up.md) | mentions `UR2UP` 2× |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ur2up__Imm` | `0x1884` | `UPRONLY:UPR :URa /B3B0("B0"):ur2up_selA *:Sb` |
| `ur2up__URb` | `0x1c84` | `UPRONLY:UPR :URa /B3B0("B0"):ur2up_selA :URb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UR2UP_Ib`, ``SIDL_NAMES@UR2UP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ur2up__Imm`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [31:24] | `Ra` | 8 | `URa` |
| [77:76] | `op` | 2 | `ur2up_selA` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ur2up__Imm` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ur2up__Imm` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ur2up__URb` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ur2up__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ur2up__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `UR2UP` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ur2up.md`](../../sm90/instr/ur2up.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
