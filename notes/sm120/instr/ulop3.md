# ULOP3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ULOP3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1292`, `0x1892`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Three-input uniform bitwise LUT:** `URd = LUT(URa, URb|imm32, URc)`, with the 8-bit truth
table in `imm8` [79:72].  The named-op (`LOP`) flavour encodes `lop` plus the `[~]` source
inversions into that same byte (`TABLES_op_0` for the register form, `TABLES_op_1` for the
immediate one), so both flavours are the one encoding with either a literal or a folded
table.  `pop` [80] is `POR`/`PAND`, `UPu` [83:81] the uniform-predicate output, and the `.X`
alternates add a `UPp` input ([`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § Semantics,
§ Bit layout).  Uniform twin of [`LOP3`](../../sm90/instr/lop3.md).

8 CLASS over two opcodes: `0x1292` (register `URb`) and `0x1892` (32-bit immediate at
[63:32]).  Shape `ULOP3[.LUT] [UPu,] URd, URa, URb|imm32, URc, imm8 [, UPp]`, with `URd`
[23:16], `URa` [31:24], the second source in the `Sb` slot and `URc` at [71:64].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the truth-table index is `(c, b, a)`, not `(a, b, c)`: bit
  `i` of the result is `LUT[(c_i) | (b_i)<<1 | (a_i)<<2]`, i.e. `URa` and `URc` are swapped
  relative to `LOP3`.  Verified against 15 LUT values; the named-op tables (`AND` = 0x80,
  `OR` = 0xFE, `XOR` = 0x96, `PASS_B` = 0xCC) are invariant under the swap, which is why the
  LOP forms "just work".  The `imm32` form and `~` inversion on sources (LOP mode) are
  verified too ([`test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) header,
  [`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the uniform-RF read service was measured *with this
  instruction* as the sensor: a three-row `ULOP3` stream alone takes 387 clocks for 128
  instructions (3.023 clocks/op) while the same three operands in one row run at 2.039
  clocks/op — one distinct row at about 1 inst/clock, two rows about 0.5, three about 0.333;
  rotating three consecutive URs average 1.5 row reads/instruction (about 0.655 inst/clock),
  three even-numbered URs 0.497, three indices four apart about 0.341
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Uniform RF is organized as 20 rows of
  four 32-bit words).
- **RTX 5090** — the 46-form sweep's logic/shift row (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`,
  `USGXT`, `UPRMT`, …) takes exactly 261 clocks for 256 independent operations, i.e. one
  operation per clock ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).

## sm_90 ↔ sm_120

Present in both dumps: **8** sm_90 CLASS variant(s) vs **8** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `ULOP3` 6× |
| architecture note | [`sm100/arch/tcgen05_descriptors.md`](../../sm100/arch/tcgen05_descriptors.md) | mentions `ULOP3` 2× |
| architecture note | [`sm100/instr/ulop3.md`](../../sm100/instr/ulop3.md) | mentions `ULOP3` 2× |
| decoder | [`tools/decode_ulop3.py`](../../../tools/decode_ulop3.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ulop3.py`](../../../tests/asm_construct/test_ulop3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_urf_cross_pipe.py`](../../../tests/asm_construct/probe_urf_cross_pipe.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ulop3_imm__URIR_URIR` *(ALT)* | `0x1892` | `[/lop] /LOP_POP("POR"):pop :UPu :URd [~] :URa *:Sb [~] :URc [!]:UPp` |
| `ulop3_imm_optionalUPp__URIR_URIR` *(ALT)* | `0x1892` | `[/lop] :UPu :URd [~] :URa *:Sb [~] :URc` |
| `ulop3_lut__URURUR_URURUR` | `0x1292` | `[/lut] /LOP_POP("POR"):pop :UPu :URd :URa :URb :URc *:imm8 [!]:UPp` |
| `ulop3_lut__URuIUR_URIR` | `0x1892` | `[/lut] /LOP_POP("POR"):pop :UPu :URd :URa *:Sb :URc *:imm8 [!]:UPp` |
| `ulop3_lut_optionalUPp__URURUR_URURUR` *(ALT)* | `0x1292` | `[/lut] :UPu :URd :URa :URb :URc *:imm8` |
| `ulop3_lut_optionalUPp__URuIUR_URIR` *(ALT)* | `0x1892` | `[/lut] :UPu :URd :URa *:Sb :URc *:imm8` |
| `ulop3_noimm__URURUR_URURUR` *(ALT)* | `0x1292` | `[/lop] /LOP_POP("POR"):pop :UPu :URd [~] :URa [~] :URb [~] :URc [!]:UPp` |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` *(ALT)* | `0x1292` | `[/lop] :UPu :URd [~] :URa [~] :URb [~] :URc` |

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
| `SIDL_NAME` | ``SIDL_NAMES@ULOP3_Ib`, ``SIDL_NAMES@ULOP3_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ulop3_imm__URIR_URIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `pop` |
| [83:81] | `Pu` | 3 | `UPu` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |
| [79:72] | `imm8` | 8 | TABLES_op_1(lop,URa@invert,URc@invert) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ulop3_imm__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_imm__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_imm__URIR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_imm__URIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_imm_optionalUPp__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_imm_optionalUPp__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_imm_optionalUPp__URIR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_imm_optionalUPp__URIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_lut__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_lut__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_lut__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop3_lut__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_lut__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_lut__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_lut__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_lut__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_lut__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_lut_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_lut_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_lut_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop3_lut_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_lut_optionalUPp__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_lut_optionalUPp__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_lut_optionalUPp__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_lut_optionalUPp__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_lut_optionalUPp__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop3_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulop3_noimm_optionalUPp__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
