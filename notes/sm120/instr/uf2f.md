# UF2F — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UF2F` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x125b`, `0x185b`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath float↔float format conversion:** one uniform source (a register, or a
32-bit self-encoded immediate) converted to one uniform destination, with both formats named
by a single 6-bit `dstfmt.srcfmt` field at [86:84]+[77:75].  The dump splits it into
`f32_downconvert`, `f32_upconvert` and `f32_upconvert_swap` — six CLASSes, the swap family
marked ALT — so the direction comes from the CLASS variant, not from the mnemonic.  Modifiers:
`ftz` [80] (noftz/FTZ), `rnd` [79:78] (`Round1`, default RN), and `hsel` (`HSEL`, default `H0`)
on the upconvert register class, which picks the half of the source word.  `IDEST_SIZE` is 32,
`ISRC_B_SIZE` is 16 or 32 depending on the class, and the only pipe is `udp_pipe`
(`INST_TYPE_COUPLED_MATH`).

`UF2F` has no sm_90 note and is absent from the sm_90 dump — the sm_90 uniform ALU has no FP
half ([`../index.md`](../index.md) § Blackwell-only instructions).  It is the uniform-register
counterpart of the MIO `F2F`, not a variant of it: the fixed uniform lane absorbs conversions at
one per clock, whereas 32-bit `F2F/F2I/I2F` sit on `mio_pipe`/`VQ_MUFU` at about 0.125
inst/clock ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family
admission and execution pipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2F` is in the conversion row of the 46-form sweep, and
  the note records that "`UIADD3.64` and the two-word-result `UIMAD.WIDE` retain that slope,
  as do two-UP-output `UPLOP3` and all tested conversion forms": 256 operations in exactly
  261 clocks, one per clock after a five-clock boundary
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2F.F16.F32 URd, UR8`, a single source in the
  UR8--UR11 row; cross-row sources change the measured rate through the shared 128-bit row
  read, not through the converter (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **Not measured on the sm_120 part** — the conversion itself: no rounding, `.FTZ`, NaN,
  denormal, `HSEL` or src/dst-format combination of `UF2F` has been checked on silicon.  The
  probe keeps "independent, dead UR destinations and never waits for their results"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `F32 → F16/BF16` writes low 16 bits with upper 16 bits zeroed (`0x00003e00`), and `F16/BF16 → F32` extracts `.H0`/`.H1` and widens to `F32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UF2F` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UF2F` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uf2f_f32_downconvert__URIR_URIR` | `0x185b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd :Sb` |
| `uf2f_f32_downconvert__UUU_UUU` | `0x125b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd [-] [||] :URb` |
| `uf2f_f32_upconvert__URIR_URIR` | `0x185b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd :Sb` |
| `uf2f_f32_upconvert__UUU_UUU` | `0x125b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `uf2f_f32_upconvert_swap__URIR_URIR` *(ALT)* | `0x185b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd :Sb` |
| `uf2f_f32_upconvert_swap__UUU_UUU` *(ALT)* | `0x125b` | `/FTZ("noftz"):ftz [/dstfmt].srcfmt /Round1("RN"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `16`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UF2F_Imm`, ``SIDL_NAMES@UF2F_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uf2f_f32_downconvert__URIR_URIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [86:84]+[77:75] | `dstfmt.srcfmt` | 6 | *dstfmt.srcfmt |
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
| `uf2f_f32_downconvert__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_downconvert__URIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2f_f32_downconvert__UUU_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_downconvert__UUU_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2f_f32_downconvert__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2f_f32_upconvert__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_upconvert__URIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2f_f32_upconvert__UUU_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_upconvert__UUU_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2f_f32_upconvert__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2f_f32_upconvert__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2f_f32_upconvert_swap__URIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_upconvert_swap__URIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2f_f32_upconvert_swap__UUU_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2f_f32_upconvert_swap__UUU_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2f_f32_upconvert_swap__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2f_f32_upconvert_swap__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UF2F`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
