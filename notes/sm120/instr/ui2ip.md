# UI2IP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`UI2IP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x124f`, `0x184f`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed integer→integer conversion:** three uniform source slots — `URa`
[31:24], `URb` [39:32] (replaceable by a 32-bit immediate in [63:32]) and `URc` [71:64] — into
one 32-bit uniform destination. `dstfmt` [78:76] is `DSTFMT_i2i` (U8, S8, U16, S16 only),
`satrelu` (slot `iswzA`, [75:74]) has three legal values (nosatrelu, SAT, SATRELU/RELU), and
`extract_limited` (slot `memType`, [73:72]) selects the H0/H1 half. Two legality rules are
dumped: `EXTRACT` is only allowed with an 8- or 16-bit destination, and `.RELU` is not allowed
with an unsigned destination. Six CLASSes: the base family plus `_24` and `_28`, each in a
three-register and an immediate form. `IDEST_SIZE` 32, all sources 32-bit, `udp_pipe`.

The `_24`/`_28` families are the 4-bit and 2-bit packing densities of the scalar `I2IP`, which
packs several destination elements into one 32-bit register from a single S32 source, and the
`P` is that packing ([`../../sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md) § Semantics). The
uniform form widens the source to three slots; which slot supplies the value and what the other
two contribute is *not* stated by the dump and no test assigns it. Blackwell-only here: no
sm_90 note, absent from the sm_90 dump ([`../index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2IP.S8.S32 URd, UR8, UR9, UR10`, the three-source form
  with every source in the UR8--UR11 row; the same three sources in three distinct rows cost
  about 0.333 inst/clock, so a three-UR operand pitch is what makes packed conversion expensive,
  not the conversion body (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the RTX 5090 part** — no packed result of `UI2IP` is read back: packing
  order, saturation, `.RELU`, the `EXTRACT` half and the `_24`/`_28` densities are all unverified
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).

## sm_90 ↔ sm_120

`UI2IP` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UI2IP` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ui2ip_24__URURUR_UUU` | `0x124f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa :URb :URc [/extract_limited]` |
| `ui2ip_24__URsIUR_URRI` | `0x184f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa *:Sb :URc [/extract_limited]` |
| `ui2ip_28__URURUR_UUU` | `0x124f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa :URb :URc [/extract_limited]` |
| `ui2ip_28__URsIUR_URRI` | `0x184f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa *:Sb :URc [/extract_limited]` |
| `ui2ip__URURUR_UUU` | `0x124f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa :URb :URc /EXTRACT("H0"):extract_limited` |
| `ui2ip__URsIUR_URRI` | `0x184f` | `[/dstfmt] [/srcfmt] /SATRELU_ui2ip("nosatrelu_ui2ip"):satrelu :URd :URa *:Sb :URc /EXTRACT("H0"):extract_limited` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UI2IP_Ib`, ``SIDL_NAMES@UI2IP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ui2ip_24__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [78:76] | `dstfmt` | 3 | *dstfmt |
| [75:74] | `iswzA` | 2 | `satrelu` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [73:72] | `memType` | 2 | `extract_limited` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ui2ip_24__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip_24__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip_24__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip_24__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2ip_24__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip_24__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip_24__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_24__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_24__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip_24__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip_24__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip_24__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip_24__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip_24__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_24__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_28__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip_28__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip_28__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip_28__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2ip_28__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip_28__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip_28__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_28__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_28__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip_28__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip_28__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip_28__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip_28__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip_28__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip_28__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2ip__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid satrelu field value |
| `ui2ip__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2ip__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ui2ip__URsIUR_URRI` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ui2ip__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2ip__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ui2ip__URsIUR_URRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UI2IP`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
