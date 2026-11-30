# UI2F — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UI2F` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x125a`, `0x185a`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath integer→float conversion:** one 32-bit uniform source — a register `URb`, or a
32-bit immediate in [63:32] (`ui2f__IS_32b`, `ui2f__IU_32b`) — into one 32-bit uniform
destination. `dstfmt` [77:75] is `DSTFMT_F16_F32_BF16` (F16, F32, BF16; default F32), `srcfmt`
[85:84]+[74] is `SRCFMT_U32_S32` (U32/S32; default S32, hard-wired S32 in `IS_32b`), and `rnd`
[79:78] is `Round1` (RN, RM, RP, RZ; default RN). The remaining two of the five CLASSes,
`UR_16b` and `UR_8b`, convert one 16-bit half (`hsel`, H0/H1) or one 8-bit byte (`bsel`,
B0--B3) of the source uniform register. `IDEST_SIZE` 32, `ISRC_B_SIZE` 32, `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: `UI2F` has no sm_90 note and is absent from the sm_90 dump — the
sm_90 uniform ALU has no FP half ([`../index.md`](../index.md) § Blackwell-only instructions).
The scalar `I2F` reuses the `sz`/`stride` bit positions and its `Round1` set is silicon-verified
on SM120 for S32/U32/S16/U16 → F32 (RN default, `.RZ` = rnd=3)
([`../../sm90/instr/i2f.md`](../../sm90/instr/i2f.md) § Verified: silicon-verified semantics
(SM120)) — for the scalar instruction only, and not for the F16/BF16 destinations.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary, and "all tested conversion forms" keep that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2F.F32.S32 URd, UR8`, source in the single row
  UR8--UR11, so the figure is admission and not collection; three distinct source rows drop such
  a stream to about 0.333 inst/clock (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **Not measured on the RTX 5090 part** — no converted value of `UI2F` is read back: rounding
  modes, the F16 and BF16 destinations, the `hsel`/`bsel` sub-word selects and out-of-range
  inputs are unverified for this mnemonic, and the probe never waits for a result
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S32`/`U32 → F32`/`F16` under `.RN` (`0x7fffffff → 0x4f000000`) and `.RZ` (`0x7fffffff → 0x4effffff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UI2F` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UI2F` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ui2f__IS_32b` | `0x185a` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt /S32ONLY("S32"):srcfmt /Round1("RN"):rnd :URd *:Sb` |
| `ui2f__IU_32b` | `0x185a` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :URd *:Sb` |
| `ui2f__UR_16b` | `0x125a` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :URd :URb /HSEL("H0"):hsel` |
| `ui2f__UR_32b` | `0x125a` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt /SRCFMT_U32_S32("S32"):srcfmt /Round1("RN"):rnd :URd :URb` |
| `ui2f__UR_8b` | `0x125a` | `/DSTFMT_F16_F32_BF16("F32"):dstfmt [/srcfmt] /Round1("RN"):rnd :URd :URb /B3B0("B0"):bsel` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UI2F_I`, ``SIDL_NAMES@UI2F_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ui2f__IS_32b`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:75] | `sz` | 3 | `dstfmt` |
| [85:84]+[74:74] | `srcfmt` | 3 | *srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `URd` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ui2f__IS_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2f__IS_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2f__IU_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2f__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2f__UR_16b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2f__UR_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2f__UR_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `ui2f__UR_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2f__UR_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2f__UR_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2f__UR_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2f__UR_8b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2f__UR_8b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2f__UR_8b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UI2F`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
