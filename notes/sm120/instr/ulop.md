# ULOP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ULOP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1292`, `0x1892`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Two-input uniform bitwise logic:** `URd = lop(URa, URb|imm32)`, where `lop` is one of the
named operations (`AND`, `OR`, `XOR`, `PASS_B`) with an optional `[~]` inversion on `URa`
and on `URb`.  The dump folds the `lop`+invert pair into the same 8-bit field [79:72] that
the [`ULOP3`](../../sm90/instr/ulop3.md) LUT forms carry literally (`TABLES_op_3(lop,
URa@invert)`), and pins the third source slot `Ra_URc` [71:64] — so `ULOP` is the
two-input member of the uniform logic family, the uniform twin of
[`LOP`](../../sm90/instr/lop.md) ([`sm90/instr/ulop.md`](../../sm90/instr/ulop.md) § Variants,
§ Encoding).

4 CLASS over two opcodes: `0x1292` with a `URb` register source and `0x1892` with a 32-bit
immediate at [63:32].  Shape `ULOP[.lop] [UPu,] URd, [~]URa, [~]URb|Sb [, UPp]`, with
`URd` [23:16], `URa` [31:24], `UPu` [83:81], `UPp` [89:87] and its `!` at [90], and `pop`
(`POR`/`PAND`) at [80].  Both opcodes are shared with `ULOP3`, so the mnemonic distinction is
the pinned third source plus the 2-input truth table, not the opcode.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing is measured for `ULOP` itself: the sm_90-side
  reference is dump-derived only and no probe or bench isolates the mnemonic.  The measured
  fact that applies is pipe-level: the fixed uniform scalar class is one fully pipelined UDP
  lane per subcore with admission capacity of one instruction per clock, and `ULOP/ULOP3` is
  in the sweep's logic/shift row, where 256 independent operations take exactly 261 clocks
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
  The form the probe exercises is `ULOP.XOR URd, UR8, UR9`
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)
  `OPS["ulop"]`).
- **Not measured**: the predicate output `UPu` / `pop` combination on the uniform forms has
  no silicon result recorded, and neither has the `[~]` on `URb`.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `AND`/`OR`/`XOR`/`PASS_B` with `UPu = (URd != 0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ulop.md`](../../sm90/instr/ulop.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ulop.md`](../../sm100/instr/ulop.md) | mentions `ULOP` 2× |
| architecture note | [`sm103/instr/ulop.md`](../../sm103/instr/ulop.md) | mentions `ULOP` 2× |
| architecture note | [`sm107/instr/ulop.md`](../../sm107/instr/ulop.md) | mentions `ULOP` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ulop_imm_` *(ALT)* | `0x1892` | `[/lop] /LOP_POP("POR"):pop :UPu :URd [~] :URa *:Sb [!]:UPp` |
| `ulop_imm_optionalUPp_` *(ALT)* | `0x1892` | `[/lop] :UPu :URd [~] :URa *:Sb` |
| `ulop_noimm__URURUR` *(ALT)* | `0x1292` | `[/lop] /LOP_POP("POR"):pop :UPu :URd [~] :URa [~] :URb [!]:UPp` |
| `ulop_noimm_optionalUPp__URURUR` *(ALT)* | `0x1292` | `[/lop] :UPu :URd [~] :URa [~] :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@ULOP3_Ib` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ulop_imm_`); the other CLASSes differ in their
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
| [71:64] | `Ra_URc` | 8 | *255 |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |
| [79:72] | `imm8` | 8 | TABLES_op_3(lop,URa@invert) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ulop_imm_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop_imm_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop_imm_optionalUPp_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop_imm_optionalUPp_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop_imm_optionalUPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop_noimm__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop_noimm__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop_noimm__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop_noimm__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop_noimm_optionalUPp__URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop_noimm_optionalUPp__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop_noimm_optionalUPp__URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulop_noimm_optionalUPp__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `ULOP` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ulop.md`](../../sm90/instr/ulop.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
