# UBREV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UBREV` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x12be`, `0x18be`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform bit reverse** — `BREV`'s uniform twin: `URd = bit_reverse(URb)`, i.e. bit 0 becomes
bit 31 and bit 1 becomes bit 30.  Two CLASSes in the sm120 dump: register source (`0x12be`,
`URd, URb`) and immediate source (`0x18be`, `URd, imm32`, the 32-bit immediate occupying the
`Ra_offset` field at `[63:32]`).  There is no width or byte-select modifier; the guard is the
uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 9/9 cases pass: RUR (parameter input) and RIR (immediate
  `0x0F0F0F0F`) forms, bit 0 ↔ bit 31
  ([`sm90/instr/ubrev.md`](../../sm90/instr/ubrev.md) § Semantics,
  [`test_ubrev.py`](../../../tests/asm_construct/test_ubrev.py)).
- **RTX 5090 (GB202)** — the uniform-datapath recipe measured while verifying it: a UR freshly
  written by `LDCU` is not reliably readable by the first udp consumer of a kernel (it returns
  the previous launch's value) and needs a dummy udp read such as `UMOV` first; a GPR-pipe
  consumer of a udp-written UR needs an intervening udp instruction; and `LDCU` parameter
  reads lag ~4 launches when the CUBIN module is reused
  ([`sm90/instr/ubrev.md`](../../sm90/instr/ubrev.md) § SM120 verification notes).
- **RTX 5090 (GB202)** — pipe level: `UBREV` is one of the logic/shift forms in the 46-form
  coupled-UDP sweep, at 261 clocks for 256 independent operations
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ubrev.md`](../../sm90/instr/ubrev.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § SM120 verification notes (uniform-datapath behavior) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ubrev.md`](../../sm100/instr/ubrev.md) | mentions `UBREV` 2× |
| architecture note | [`sm103/instr/ubrev.md`](../../sm103/instr/ubrev.md) | mentions `UBREV` 2× |
| architecture note | [`sm107/instr/ubrev.md`](../../sm107/instr/ubrev.md) | mentions `UBREV` 2× |
| decoder | [`tools/decode_ubrev_ubmsk.py`](../../../tools/decode_ubrev_ubmsk.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_bitops.py`](../../../tools/decode_bitops.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ubrev.py`](../../../tests/asm_construct/test_ubrev.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ubrev__URURUR_URUR` | `0x12be` | `:URd :URb` |
| `ubrev__URuIUR_URI` | `0x18be` | `:URd *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UBREV_Ib`, ``SIDL_NAMES@UBREV_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ubrev__URURUR_URUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `URd` |
| [39:32] | `Rb` | 8 | `URb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ubrev__URURUR_URUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ubrev__URURUR_URUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ubrev__URURUR_URUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ubrev__URuIUR_URI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ubrev__URuIUR_URI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
