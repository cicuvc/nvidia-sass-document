# UI2IP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UI2IP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x124f`, `0x184f`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed integer→integer conversion:** converts **two** signed 32-bit uniform
inputs — `URa` [31:24] and `URb` [39:32] (or a 32-bit signed immediate `Sb` in [63:32]) — to
two narrow `W`-bit integer elements `a'`, `b'` (`W` ∈ {16, 8, 4, 2}), packs the `2W`-bit pair
into the **low** `2W` bits of `URd` (`URa` in the upper slot `[2W-1:W]`, `URb`/`Sb` in the
lower slot `[W-1:0]`), and fills the **upper** `32 - 2W` bits of `URd` from the accumulator
register `URc` [71:64]:

- `U16` / `S16` (`W = 16`): `URd = (a' << 16) | b'`. `URc` is ignored and `.H0` / `.H1`
  produce identical results.
- `U8` / `S8` (`W = 8`):
  - `.H0` (`memType[0] = 0`): `URd = ((URc & 0xFFFF) << 16) | (a' << 8) | b'` (shift-left and
    append into the low half).
  - `.H1` (`memType[0] = 1`): `URd = (URc & 0xFFFF0000) | (a' << 8) | b'` (preserve upper half
    of `URc`, replace low half).
- `U4` / `S4` (`W = 4`, `.24`): `URd = ((URc & 0x00FFFFFF) << 8) | (a' << 4) | b'` (keeps the
  low 24 bits of `URc`, shifted left by 8).
- `U2` / `S2` (`W = 2`, `.28`): `URd = ((URc & 0x0FFFFFFF) << 4) | (a' << 2) | b'` (keeps the
  low 28 bits of `URc`, shifted left by 4).

Chaining `2×` `.H0`, `4×` `.24`, or `8×` `.28` with `URc = URd` (starting from `URZ`) packs
4 bytes, 8 nibbles, or 16 two-bit values into one 32-bit uniform register, pushing two elements
per instruction into the LSBs.

Per-element conversion of signed 32-bit `x` is controlled by `dstfmt` [78:76] (`U8`=0, `S8`=1,
`U16`=2, `S16`=3, `U2`=4, `S2`=5, `U4`=6, `S4`=7) and `satrelu` (slot `iswzA`, [75:74]):

- `nosatrelu` (0): pure bit truncation `x & ((1 << W) - 1)` (identical for signed and unsigned).
- `SAT` (1): saturates signed `S{W}` to `[-2^(W-1), 2^(W-1) - 1]` and unsigned `U{W}` to
  `[0, 2^W - 1]` (clamping negative `S32` inputs to `0`), then masks to `W` bits.
- `RELU` / `SATRELU` (2, signed `dstfmt` only): clamps `x` to `[0, 2^(W-1) - 1]` — performs
  **both** ReLU (`max(x, 0)`) and positive saturation.

Six CLASSes: the base 8/16-bit family plus `_24` (4-bit) and `_28` (2-bit), each in a
three-register (`0x124f`) and an immediate (`0x184f`) form. `IDEST_SIZE` 32, all sources
32-bit, `udp_pipe`. Blackwell-only: no sm_90 counterpart ([`../index.md`](../index.md) §
Blackwell-only instructions); compare scalar [`../../sm90/instr/i2ip.md`](../../sm90/instr/i2ip.md).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2IP.S8.S32 URd, UR8, UR9, UR10`, the three-source form
  with every source in the UR8--UR11 row; the same three sources in three distinct rows cost
  about 0.333 inst/clock, so a three-UR operand pitch is what makes packed conversion expensive,
  not the conversion body (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **RTX 5090 (GB202, sm_120)** — functional verification across all 6 CLASSes, all 8 `dstfmt`
  formats (`U8`/`S8`/`U16`/`S16`/`U4`/`S4`/`U2`/`S2`), all legal `satrelu` modes
  (`nosatrelu`/`SAT`/`RELU`/`SATRELU`), `.H0`/`.H1`/`.24`/`.28`, register (`URb`) and 32-bit
  immediate (`Sb`) forms, chained packing (`2× U8.H0`, `4× U4.24`), and predicated-off `@UP0`
  preservation matches the model above bit-for-bit
  ([`test_ui2ip.py`](../../../tests/asm_construct/test_ui2ip.py)).
- **RTX 5090 (GB202, sm_120)** — illegal-encoding checks: `satrelu = 2` (`RELU`) with any
  unsigned `dstfmt` (`U8`/`U16`/`U4`/`U2`) and `satrelu = 3` (`INVALID3`) trap with CUDA error
  715 (`CUDA_ERROR_ILLEGAL_INSTRUCTION`). Mismatched `extract_limited` (`memType` [73:72]) does
  **not** trap: `U8`/`S8` only inspects bit [72] (`2` aliases `H0`, `3` aliases `H1`), while
  `U4`/`S4`/`U2`/`S2` ignore `memType` [73:72] completely (`H0`/`H1` still perform `.24`/`.28`
  packing).

## sm_90 ↔ sm_120

`UI2IP` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UI2IP` 1× |
| test / probe | [`tests/asm_construct/test_ui2ip.py`](../../../tests/asm_construct/test_ui2ip.py) | exercises the instruction (presence only) |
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
