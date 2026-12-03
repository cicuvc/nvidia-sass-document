# UFSEL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFSEL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1251`, `0x1851`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 select:** `@UPg UFSEL.FTZ URd, URa, URb, [!]UPp` forwards one of two
uniform-register sources to a uniform-register destination under a *uniform predicate source*.
The operand shape is the integer uniform select's with float source modifiers added: `URd`
[23:16]; `URa` [31:24] with absolute [73] / negate [72]; `URb` [39:32] with absolute [62] /
negate [63]; the select predicate is `Pp` [89:87] with its invert bit `[!]` at [90], and the
instruction guard `UPg` [14:12]/[15] is a separate predicate.  `ftz` is [80]; there is no
comparison field anywhere in the class, so the predicate is the only select control the dump
provides.

Two CLASS: the register form and an `Sb` form whose second source is a float immediate at
[63:32].  `IDEST_SIZE` 32, pipe `udp_pipe`, `INST_TYPE_COUPLED_MATH`.  Blackwell-only: absent
from the sm_90 dump ([`index.md`](../index.md) § Blackwell-only instructions), which also
records that the sm_90 uniform ALU has no FP half.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms for which 256 independent
  operations take exactly 261 clocks, the common `T(N) = N + 5` slope; it sits in the sweep's
  "floating point" row with `UFADD`, `UFMUL`, `UFFMA`, `UFMNMX` and `UFSET`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSEL URd, UR8, UR9, UPT`: both sources inside one
  row and the predicate disabled with `UPT`, so the timed body isolates UDP admission
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).  On the
  read side distinct source rows, not operand count, are the limit — about 0.5 inst/clock for
  two rows and about 0.333 for three (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **RTX 5090** — the measured select direction belongs to the integer sibling
  [`USEL`](../../sm90/instr/usel.md): `URd = UPp ? URa : URb`, `[!]UPp` included, correct in the
  32-bit form.  No equivalent test exists for `UFSEL`.
- **Not measured on the sm_120 part** — every `UFSEL`-specific result: the source polarity for
  `UPp`/`!UPp`, the `Sb` immediate form and `.FTZ`; the probe never reads a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `UPT` selects `URa`, `!UPT` selects `URb`, and `.FTZ` flushes subnormal output to `0.0` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFSEL` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFSEL` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufsel__URURUR_UUU` | `0x1251` | `/FTZ("noftz"):ftz :URd [-] [||] :URa [-] [||] :URb [!]:UPp` |
| `ufsel__URsIUR_URIR` | `0x1851` | `/FTZ("noftz"):ftz :URd [-] [||] :URa :Sb [!]:UPp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFSEL_Imm`, ``SIDL_NAMES@UFSEL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufsel__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [62:62] | `Sb_absolute` | 1 | URb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ufsel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufsel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufsel__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufsel__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufsel__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsel__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFSEL`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
