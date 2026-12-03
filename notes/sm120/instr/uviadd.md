# UVIADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UVIADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1249`, `0x1849`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed integer add:** `URd = URa + URb` on sub-word lanes, with one optional
negate. `fmt` (slot `sz`, [75:73]) is `FMT_viadd` with six legal values — U32, U16x2, S32, S16x2,
U8x4, S8x4 — so one opcode covers a scalar add and a 2×16 or 4×8 per-lane add; `isat` (bit [80])
is noisat/ISAT, `URa@negate` sits at [72] and `URb@negate` at [63], and the dump rejects both at
once (`nA-URb`, `Ra-nURb`). Two CLASSes: three-register, and `[-]URa` with a 32-bit immediate
second addend in [63:32]. `IDEST_SIZE` 32, both sources 32-bit, `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `VIADD` uses the same
`fmt` field with the same six `FMT_viadd` values, and its silicon-verified behaviour on RTX 5090
(14-case battery) is: one negate at most; `.ISAT` saturates per lane (S32 at the 32-bit limits,
S16x2 per half-word); packed forms wrap lane-wise without `.ISAT`
([`../../sm90/instr/viadd.md`](../../sm90/instr/viadd.md) § SM120 verification). The uniform
form's lane behaviour was not measured.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UVIADD.U8x4 URd, UR8, UR9`, the packed 4×8 form with both
  sources in the single row UR8--UR11; the packed formats cost no more than the scalar ones in
  that sweep, which the note reads as "no tested internal function has an initiation interval
  above one clock" ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no summed or saturated lane value of `UVIADD` is read
  back: per-lane wrap, `.ISAT`, the `[-]` negates and the six formats are unverified for this
  mnemonic, and no `UVIADD` dependency distance is recorded (the only measured same-class UDP
  chain is `UIADD3`→`UIADD3` at minG 2,
  [`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).

## sm_90 ↔ sm_120

`UVIADD` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UVIADD` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uviadd__URURUR_UUU` | `0x1249` | `[/fmt] /ISAT("noisat"):isat :URd [-] :URa [-] :URb` |
| `uviadd__URuIUR_URIR` | `0x1849` | `[/fmt] /ISAT("noisat"):isat :URd [-] :URa *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UVIADD_Ib`, ``SIDL_NAMES@UVIADD_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uviadd__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [75:73] | `sz` | 3 | `fmt` |
| [80:80] | `ftz` | 1 | `isat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uviadd__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `uviadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uviadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uviadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uviadd__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uviadd__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `uviadd__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-nURb) |
| `uviadd__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `uviadd__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uviadd__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uviadd__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UVIADD`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
