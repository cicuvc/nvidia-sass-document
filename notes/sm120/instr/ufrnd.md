# UFRND — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`UFRND` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x125d`, `0x185d`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath float round-to-integral:** `URd = round(URb, rnd)` with the result kept in the
source's own floating-point format. The 12 CLASSes are {F32, F16, BF16} × {register `URb`,
immediate} × {base, `_swap` ALT}. `rnd` [79:78] is `Round3` — ROUND (default), FLOOR, CEIL,
TRUNC; `ftz` [80] is noftz/FTZ; `fmt` [86:84]+[77:75] is `F32ONLY` in the f32 classes and
optional in the f16/bf16 ones. The register classes carry `[-]` and `[||]` on the source plus
`hsel` (H0/H1) for the 16-bit formats; the `_I` classes take the source as an immediate, a
16-bit `F16Imm` in [47:32] for f16 and a 32-bit `Sb` otherwise. `IDEST_SIZE` 32, `ISRC_B_SIZE`
16 or 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `FRND` has the same
`dstfmt.srcfmt`/`stride`/`ftz` layout and the same `[-]`/`[||]`/`swap` vocabulary, reads `swap`
as byte-endianness reversal, and leaves the mapping of the `Round3` codes to IEEE-754 modes as an
open item ([`../../sm90/instr/frnd.md`](../../sm90/instr/frnd.md) § Modifiers, § Open questions);
the dump supplies the four names above, not their arithmetic.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary, with "all tested conversion forms" keeping that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFRND.F32.TRUNC URd, UR8`, source in the single row
  UR8--UR11, so the figure is admission rather than rounding latency; the timed body stays at or
  below 256 instructions, which that note requires to keep clear of the common front-end/fetch
  increment (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the RTX 5090 part** — no rounded value of `UFRND` is read back: the ROUND vs
  FLOOR vs CEIL vs TRUNC results, `.FTZ`, the f16/bf16 formats, `hsel` and the `_swap` ALT
  classes are unverified for this mnemonic
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).

## sm_90 ↔ sm_120

`UFRND` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFRND` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufrnd__bf16_I` | `0x185d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd :Sb` |
| `ufrnd__bf16_URb` | `0x125d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `ufrnd__f16_I` | `0x185d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd F16Imm(64):Sb` |
| `ufrnd__f16_URb` | `0x125d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `ufrnd__f32_I` | `0x185d` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :URd :Sb` |
| `ufrnd__f32_URb` | `0x125d` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :URd [-] [||] :URb` |
| `ufrnd_swap__bf16_I` *(ALT)* | `0x185d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd :Sb` |
| `ufrnd_swap__bf16_URb` *(ALT)* | `0x125d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `ufrnd_swap__f16_I` *(ALT)* | `0x185d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd F16Imm(64):Sb` |
| `ufrnd_swap__f16_URb` *(ALT)* | `0x125d` | `/FTZ("noftz"):ftz [/fmt] /Round3("ROUND"):rnd :URd [-] [||] :URb /HSEL("H0"):hsel` |
| `ufrnd_swap__f32_I` *(ALT)* | `0x185d` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :URd :Sb` |
| `ufrnd_swap__f32_URb` *(ALT)* | `0x125d` | `/FTZ("noftz"):ftz /F32ONLY("F32"):fmt /Round3("ROUND"):rnd :URd [-] [||] :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFRND_I`, ``SIDL_NAMES@UFRND_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufrnd__bf16_I`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [86:84]+[77:75] | `dstfmt.srcfmt` | 6 | *fmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `URd` |
| [47:32] | `Sb` | 16 | `Sb convertFloatType(1==1, E8M7Imm, E8M7Imm)` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ufrnd__bf16_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__bf16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd__bf16_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__bf16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd__bf16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `ufrnd__bf16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd__f16_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__f16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd__f16_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__f16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd__f16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `ufrnd__f16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd__f32_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__f32_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd__f32_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd__f32_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd__f32_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__bf16_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__bf16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__bf16_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__bf16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd_swap__bf16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `ufrnd_swap__bf16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__f16_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__f16_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__f16_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__f16_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd_swap__f16_URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid hsel field value |
| `ufrnd_swap__f16_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__f32_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__f32_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufrnd_swap__f32_URb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufrnd_swap__f32_URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufrnd_swap__f32_URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFRND`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
