# UP2UR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UP2UR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1883`, `0x1c83`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-predicate-to-register move:** `UP2UR[.B0|.B1|.B2|.B3] URd, UPR[, URa, imm32|URb]`.
On silicon `UPR` is not one bit but the whole uniform-predicate file read as a bitmask (bit N =
uniform predicate UPN), so the simple form is `URd = mask`, `.Bx` inserts that mask into byte
lane x of `URd` (`<< 8*x`), and the imm/URb form adds the masked third operand:
`URd = URa + (mask & imm/URb)`.

Three CLASSes: the simple form and the immediate form share `0x1883` and are distinguished by
`URa=URZ` plus `Ra_offset=255`; the third takes a `URb` (`0x1c83`).  The `insert` (`op`) field
is [77:76]; the guard is `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the bitmask model is verified: predicate accumulation
  (`UP0`+`UP1` → 3), `VOTEU` writing the UPR file (`VOTEU.ANY UP2, PT` → 4), all four `.Bx`
  lanes, and the mask-AND addend model across every UPR/imm/URb combination
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics,
  [`test_up2ur.py`](../../../tests/asm_construct/test_up2ur.py)).
- **RTX 5090 (GB202)** — uniform predicates persist across launches exactly like the uniform
  register file, so a stale predicate bit makes UPR reads inconsistent unless the predicates
  are cleared first (the test uses an `UISETP.F` preamble over `UP0`..`UP3`)
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics).
- **RTX 5090 (GB202)** — pipe level: `UP2UR URd, UPR` is one of the uniform-predicate forms in
  the 46-form coupled-UDP sweep, at 261 clocks for 256 independent operations
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm90+sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/up2ur.md`](../../sm100/instr/up2ur.md) | mentions `UP2UR` 2× |
| architecture note | [`sm103/instr/up2ur.md`](../../sm103/instr/up2ur.md) | mentions `UP2UR` 2× |
| architecture note | [`sm107/instr/up2ur.md`](../../sm107/instr/up2ur.md) | mentions `UP2UR` 2× |
| decoder | [`tools/decode_up2ur.py`](../../../tools/decode_up2ur.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_up2ur.py`](../../../tests/asm_construct/test_up2ur.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `up2ur__Imm` | `0x1883` | `/B3B0("B0"):insert :URd UPRONLY:UPR :URa *:Sb` |
| `up2ur__URb` | `0x1c83` | `/B3B0("B0"):insert :URd UPRONLY:UPR :URa :URb` |
| `up2ur_simple_` *(ALT)* | `0x1883` | `/B3B0("B0"):insert :URd UPRONLY:UPR` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UP2UR_Ib`, ``SIDL_NAMES@UP2UR_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`up2ur__Imm`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `insert` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `up2ur__Imm` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `up2ur__Imm` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `up2ur__Imm` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `up2ur__URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `up2ur__URb` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `up2ur__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `up2ur__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `up2ur_simple_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `up2ur_simple_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm90+sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
