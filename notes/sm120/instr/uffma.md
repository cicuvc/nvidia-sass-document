# UFFMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFFMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1255`, `0x1455`, `0x1855`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 fused multiply-add:** `URd = URa * URb + URc`.  Three uniform-register
sources, or one replaced by a 32-bit self-encoded immediate (the dumped `Sb`/`Sc` forms,
[63:32]); the `-`/`||` pair belongs to the sources, never to `URd`.  Modifier fields: `fmz`
[80],[76] (nofmz_hfma2 / FMZ / FTZ — the dump names this field family after the packed-half
form), `rnd` [79:78] (`Round1`, default RN), `sat` [77]; an invalid `fmz` value is an
`ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, pipe `udp_pipe` (`INST_TYPE_COUPLED_MATH`).

`UFFMA` has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  The half-precision sibling
`UFHFMA` reuses the same opcode and sets [81] = 1 / [82] = `mode16`; that attribute pair, not
a different opcode, selects the F16/BF16 arithmetic.

It is the uniform twin of the GPR `FFMA`, but not interchangeable evidence: fusion into one
rounding is established for `FFMA` on RTX 5090 (`0x56800003` as one rounding vs `0x56800002` as
`FMUL`+`FADD`, [`../../sm90/instr/ffma.md`](../../sm90/instr/ffma.md)), never for the uniform form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — in the 46-form sweep `UFFMA` takes exactly 261 clocks for
  256 independent operations, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — its `yield=0` one-warp figure is 0.975 inst/clock, and it is one of the eight
  mnemonics in the integer/logic/float/conversion/predicate mixed stream that takes the same
  261 clocks: "switching among integer, float, conversion and predicate functions introduces
  no observable mode-change bubble".
- **RTX 5090** — the probe spelling is `UFFMA URd, UR8, UR9, UR10`, all three sources inside the
  single row UR8--UR11; with cross-row sources the shared 128-bit row read, not the fused
  arithmetic, becomes the limiter (same note § INT, FP, and MIO consumers meet at the same URF
  read service).
- **Not measured on the sm_120 part** — the arithmetic: single rounding, `.SAT`, `.FMZ`/`.FTZ`
  and NaN handling are unverified for `UFFMA`, and no dependent latency is recorded
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) never reads a
  result).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: genuine single-rounding fusion (`(1+2^-23)*(1-2^-23)-1 = -2^-46 = 0xa8800000`, non-fused would be `0`), `.FMZ` (`inf*0+1 → 1.0`), and `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFFMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFFMA` 4× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `UFFMA` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uffma__URIUR_URIUR` | `0x1855` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa :Sb [-] [||] :URc` |
| `uffma__URURI_URURI` | `0x1455` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa [-] [||] :URb :Sc` |
| `uffma__UUU_UUU` | `0x1255` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa [-] [||] :URb [-] [||] :URc` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFFMA_Imm_URc`, ``SIDL_NAMES@UFFMA_URb_Imm`, ``SIDL_NAMES@UFFMA_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uffma__URIUR_URIUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [74:74] | `watch` | 1 | URc@absolute |
| [75:75] | `sz` | 1 | URc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uffma__URIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `uffma__URIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uffma__URIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uffma__URIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uffma__URIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uffma__URURI_URURI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `uffma__URURI_URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uffma__URURI_URURI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uffma__URURI_URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uffma__URURI_URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uffma__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `uffma__UUU_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uffma__UUU_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uffma__UUU_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uffma__UUU_UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uffma__UUU_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFFMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
