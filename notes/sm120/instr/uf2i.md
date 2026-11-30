# UF2I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UF2I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x125c`, `0x185c`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath float→integer conversion:** one uniform source (a register, or an immediate
in the `Ib_*` classes — `Ib_16b` constrains it to `F16Imm(64)`) into one 32-bit uniform
destination.  Three format controls: `dstfmt` ([76:75]+[72], `DSTFMT_U8_S8_U16_S16_U32_S32`,
default S32), `srcfmt` (`cop` [86:84]; the 16-bit/bf16 CLASSes leave it implicit, and the
register ones carry `hsel`, default `H0`, instead), and `rnd` (`Round3` [79:78], default `ROUND`).
`ntz` [77] and `ftz` [80] are independent flags.  The 12 CLASSes are six operand shapes (`IU_32b`,
`Ib_16b`, `Ib_bf16`, `URb_32b`, `URb_16b`, `URb_bf16`) plus their `_swap` alternates; an invalid
`hsel` is an `ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, `ISRC_B_SIZE` 16 or 32, `udp_pipe`.

The bit layout ([86:84] `cop`, [80] `ftz`, [79:78] `stride`, [77] `ntz`, [76:75]‖[72] `dstfmt`)
is the one the scalar `F2I` uses, and the sm_90-side note documents the four `rnd` values as
ROUND = nearest-even, FLOOR, CEIL, TRUNC — verified there for the scalar form on SM120
([`../../sm90/instr/f2i.md`](../../sm90/instr/f2i.md) § Verified: silicon-verified semantics
(SM120)).  `UF2I` itself has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  ptxas emits it in descriptor
and TMA lowering as `UF2I.U32.CEIL.NTZ` ([`../../sm90/instr/ldg.md`](../../sm90/instr/ldg.md)
§ Semantics) and as `UF2I.U32.TRUNC.NTZ` after a `UFMUL`
([`../../sm90/arch/cache_descriptor.md`](../../sm90/arch/cache_descriptor.md) § When is the
descriptor generated dynamically?).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2I` is in the conversion row of the 46-form sweep: 256
  independent operations in exactly 261 clocks, one per clock after a five-clock timing
  boundary, and "all tested conversion forms" keep that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2I.S32.F32.TRUNC URd, UR8`, one source in the
  UR8--UR11 row, so the figure is admission rather than conversion latency (same note § Uniform
  RF is organized as 20 rows of four 32-bit words).
- **Not measured on the sm_120 part** — no conversion result of `UF2I` has been checked on
  silicon: rounding modes, `.NTZ`, `.FTZ`, out-of-range and NaN behaviour are unverified for this
  mnemonic, and no UF2I→consumer latency is recorded (the probe never reads a result,
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `ROUND` (RN-even), `FLOOR`, `TRUNC`, `.NTZ` (`NaN → 0`), and `U8` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UF2I` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UF2I` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uf2i__IU_32b` | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd :Sb` |
| `uf2i__Ib_16b` | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd F16Imm(64):Sb` |
| `uf2i__Ib_bf16` | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd :Sb` |
| `uf2i__URb_16b` | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `uf2i__URb_32b` | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb` |
| `uf2i__URb_bf16` | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `uf2i_swap__IU_32b` *(ALT)* | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd :Sb` |
| `uf2i_swap__Ib_16b` *(ALT)* | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd F16Imm(64):Sb` |
| `uf2i_swap__Ib_bf16` *(ALT)* | `0x185c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd :Sb` |
| `uf2i_swap__URb_16b` *(ALT)* | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `uf2i_swap__URb_32b` *(ALT)* | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt /Float32("F32"):srcfmt /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb` |
| `uf2i_swap__URb_bf16` *(ALT)* | `0x125c` | `/FTZ("noftz"):ftz /DSTFMT_U8_S8_U16_S16_U32_S32("S32"):dstfmt [/srcfmt] /Round3("ROUND"):rnd /NTZ("nontz"):ntz :URd [-] [||] :URb /HSEL("H0"):hsel` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UF2I_I`, ``SIDL_NAMES@UF2I_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uf2i__IU_32b`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [76:75]+[72:72] | `dstfmt` | 3 | `dstfmt` |
| [86:84] | `cop` | 3 | *srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `ntz` |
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
| `uf2i__IU_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i__Ib_16b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i__Ib_bf16` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i__URb_16b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2i__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i__URb_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i__URb_bf16` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2i__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__IU_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__IU_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__Ib_16b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__Ib_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__Ib_bf16` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__Ib_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__URb_16b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__URb_16b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2i_swap__URb_16b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__URb_32b` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__URb_32b` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i_swap__URb_32b` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2i_swap__URb_bf16` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2i_swap__URb_bf16` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2i_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `uf2i_swap__URb_bf16` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UF2I`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
