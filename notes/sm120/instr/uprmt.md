# UPRMT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UPRMT` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1296`, `0x1896`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform byte permute:** `URd = permute(URa, URb|imm32, URc)` — for each output byte `i`,
control nibble `i` of the second operand (LSB-first) selects a byte from the 8-byte concatenation
`{URc, URa}`: bits 1:0 give the byte index within the chosen source, bit 2 selects the source
(`0` = `URa`, `1` = `URc`), and bit 3 enables **sign-extension** of the selected byte (`0xFF` if
bit 7 of `byte[sel & 7]` is 1, else `0x00`, identical to [`PRMT`](../../sm90/instr/prmt.md)).
(An earlier note misread bit 3 as "forces `0x00` except `0xF → 0xFF`" because only byte 7 was
negative in the original test vector.)

2 CLASS: `0x1896` with the control as a 32-bit immediate at [63:32] and `0x1296` with it in
`URb`.  Fields: `URd` [23:16], `URa` [31:24], `URc` [71:64], and `idx` [72] — the `IDXOnly`
indexed-permute bit, 0 in every dumped form and ignored by GB202 hardware.  In the libcublas
corpus the control word is almost always `0x8880` with `URc = URZ` — byte 0 replicated with sign
extension into the upper three bytes ([`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) §
Verified encodings).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the nibble model above is silicon-verified for both immediate
  and `URb`-register control forms with an active second source `URc`: identity, interleave,
  cross-source byte picks (`a=0x03020100, b=0x7362, c=0x07060504 → 0x07030602`), and bit-3
  sign-extension across all 8 bytes (`a=0x83028100, c=0x87068504`: `b=0x89ab → 0x00ff00ff`,
  `b=0xba98 → 0xff00ff00`; [`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py),
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — setting `idx = 1` (bit [72]) in either the register (`0x1296`)
  or immediate (`0x1896`) form does **not** trap and produces the exact same output as `idx = 0`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — both control forms round-trip through the assembler before the launch
  (`UPRMT UR4, UR6, UR7, UR8` = `0x0000000706047296`, `UPRMT UR4, UR6, imm, UR8` =
  `0x1234567806047896`; [`tools/decode_uprmt.py`](../../../tools/decode_uprmt.py),
  [`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py)).
- **RTX 5090 (GB202, sm_120)** — `UPRMT` sits in the 46-form fixed-UDP sweep's logic/shift
  row (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`, `USGXT`, `UPRMT`): 256 independent operations
  take exactly 261 clocks, one operation per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/arch/tmem_atexit_handler.md`](../../sm100/arch/tmem_atexit_handler.md) | mentions `UPRMT` 2× |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `UPRMT` 2× |
| architecture note | [`sm100/instr/uprmt.md`](../../sm100/instr/uprmt.md) | mentions `UPRMT` 2× |
| decoder | [`tools/decode_uprmt.py`](../../../tools/decode_uprmt.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ublkred.py`](../../../tests/asm_construct/test_ublkred.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uprmt__URIUR` | `0x1896` | `/IDXOnly("IDX"):idx :URd :URa *:Sb :URc` |
| `uprmt__URURUR` | `0x1296` | `/IDXOnly("IDX"):idx :URd :URa :URb :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UPRMT_Ib`, ``SIDL_NAMES@UPRMT_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uprmt__URIUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | `idx` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uprmt__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uprmt__URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uprmt__URIUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uprmt__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uprmt__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uprmt__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uprmt__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uprmt__URURUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uprmt__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
