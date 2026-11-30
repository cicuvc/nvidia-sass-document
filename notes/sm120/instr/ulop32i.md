# ULOP32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ULOP32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1892`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Two-input uniform logic with a 32-bit immediate:** `URd = lop(URa, imm32)`.  The dump pins
the third source slot (`Ra_URc` [71:64]), so the truth table depends on `URa` and the
immediate only, and the named `lop` with its `[~]` on `URa` is folded by
`TABLES_op_3(lop, URa@invert)` into the 8-bit field [79:72] that `ULOP3`'s LUT forms carry
literally.  It is the immediate member of the family — `ULOP` with `Sb` instead of `URb`,
and a strict two-input subset of `ULOP3`'s `(URa, imm32, URc)`
([`sm90/instr/ulop32i.md`](../../sm90/instr/ulop32i.md) § Variants,
[`sm90/instr/ulop3.md`](../../sm90/instr/ulop3.md) § ULOP32I vs ULOP3 imm).  Uniform twin of
[`LOP32I`](../../sm90/instr/lop32i.md).

2 CLASS, both on opcode `0x1892`: `ulop32i_ [UPu,] URd, [~]URa, Sb [!]:UPp` and the
`optionalUPp_` alternate.  The 32-bit immediate is `Ra_offset` [63:32]; `URd` [23:16],
`URa` [31:24], `UPu` [83:81], `UPp` [89:87] with its `!` at [90], `pop` (`POR`/`PAND`) at
[80].  The dump raises `OOR_REG_ERROR` for `URd`/`URa` and `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR`
for a bad `batch_t`/`usched_info` pair.  Note the opcode is shared with `ULOP`'s immediate
form and `ULOP3`'s immediate forms, so they are told apart by the pinned operands and the
class table, not by the opcode.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing is measured for `ULOP32I` itself: no test, probe or
  bench in the repo exercises the mnemonic, and the sm_90 reference is dump-derived only.
  The pipe-level result that does apply is the fixed uniform scalar class: one fully
  pipelined UDP lane per subcore with admission capacity of one instruction per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput,
  [`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission
  and execution pipes).  `ULOP32I` is not one of the 46 swept forms, so even that row is
  class evidence rather than a measurement of this mnemonic.
- **Not measured**: the `[~]`-inverted source, the `UPu`/`pop` predicate result, and the
  legal-encoding error paths.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `AND`/`XOR`/`OR` with 32-bit immediate, `UPu = (URd != 0)`, and `.PAND` predicate combination ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ulop32i.md`](../../sm90/instr/ulop32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ulop32i.md`](../../sm100/instr/ulop32i.md) | mentions `ULOP32I` 2× |
| architecture note | [`sm103/instr/ulop32i.md`](../../sm103/instr/ulop32i.md) | mentions `ULOP32I` 2× |
| architecture note | [`sm107/instr/ulop32i.md`](../../sm107/instr/ulop32i.md) | mentions `ULOP32I` 2× |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ulop32i_` *(ALT)* | `0x1892` | `[/lop] /LOP_POP("POR"):pop :UPu :URd [~] :URa *:Sb [!]:UPp` |
| `ulop32i_optionalUPp_` *(ALT)* | `0x1892` | `[/lop] :UPu :URd [~] :URa *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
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

Bit map of the first layout (`ulop32i_`); the other CLASSes differ in their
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
| `ulop32i_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop32i_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulop32i_optionalUPp_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulop32i_optionalUPp_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulop32i_optionalUPp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `ULOP32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ulop32i.md`](../../sm90/instr/ulop32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
