# UFMUL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFMUL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1256`, `0x1856`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 multiply:** `URd = URa * URb`, with the second source replaceable by a
32-bit self-encoded immediate ([63:32]).  Two dumped CLASSes, both `IDEST_SIZE` 32 with a
uniform-register destination only, `INST_TYPE_COUPLED_MATH` on `udp_pipe`.  Modifier fields:
`fmz` [80],[76] (nofmz_hfma2 / FMZ / FTZ), `scale` (`cop` [86:84], default `noscale`), `rnd`
[79:78] (`Round1`, default RN), `sat` [77] (nosat); invalid `fmz` or `scale` values are
`ILLEGAL_INSTR_ENCODING_ERROR`s.

`scale` is the scalar `FMUL`'s power-of-two field at the same position: that note documents the
`cop` [86:84] enum as ÷2/÷4/÷8 and ×2/×4/×8 scaling defaulting to `noscale`, exact on sm_120
silicon ([`../../sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Modifiers / § Verified (SM120
bit-level verification, 2026-08)); no equivalent test exists for `UFMUL`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions); the F16/BF16 sibling `UFHADD` reuses
the `UFADD` opcode, so there is no half-precision `UFMUL` spelling in the dump.  ptxas emits it as
`UFMUL UR4, fr, 15.99` to scale a `createpolicy` fraction, then `UF2I.U32.TRUNC.NTZ`, `<<4`, `&0xf0`
([`../../sm90/arch/cache_descriptor.md`](../../sm90/arch/cache_descriptor.md)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations take
  exactly 261 clocks, i.e. `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — with `yield=0` one warp reaches 0.975 inst/clock on `UFMUL` (measured alongside
  `UFADD`, `UFFMA`, `UIMNMX`), and the 261 clocks "contain a five-clock timing boundary rather
  than a 1.0195-clock initiation interval".
- **RTX 5090** — the probe spelling is `UFMUL URd, UR8, UR9`, both sources in the single row
  UR8--UR11; a two-row source pair costs about 0.5 inst/clock and three rows about 0.333, so row
  count is the read-side limit (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **Not measured on the sm_120 part** — the arithmetic: no rounding, `.SAT`, `.FMZ`/`.FTZ`,
  denormal or NaN result of `UFMUL` has been checked on silicon, and no dependent UFMUL→consumer
  latency is recorded ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)
  never reads a result).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `inf*0 → 0x7fffffff` (canonical qNaN), `.FMZ` (`inf*0 → 0.0`), and `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFMUL` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFMUL` 3× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `UFMUL` 1× |
| architecture note | [`sm90/arch/cache_descriptor.md`](../../sm90/arch/cache_descriptor.md) | mentions `UFMUL` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufmul__URIR` | `0x1856` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Scale("noscale"):scale /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa :Sb` |
| `ufmul__UUU` | `0x1256` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Scale("noscale"):scale /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa [-] [||] :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFMUL_Imm`, ``SIDL_NAMES@UFMUL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufmul__URIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [86:84] | `cop` | 3 | `scale` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ufmul__URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ufmul__URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid scale field value |
| `ufmul__URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmul__URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmul__URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufmul__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ufmul__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid scale field value |
| `ufmul__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmul__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmul__UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufmul__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFMUL`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
