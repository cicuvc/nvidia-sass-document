# FMUL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FMUL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x220`, `0x820`, `0x1c20`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 two-operand multiply:** `Rd = Ra * Rb`, with no C operand (`ISRC_C_SIZE = 0`); both
sources accept `-`/`||` and `RZ` reads as +0.0.  FMUL is the only member of this group with a
3-bit `scale` field [86:84]: `noscale`(4), `M2`/`M4`/`M8` (×2/×4/×8) and `D2`/`D4`/`D8`
(÷2/÷4/÷8), on top of `fmz` [80],[76] = nofmz/FMZ/FTZ, `rnd` [79:78] and `sat` [77].  Because
the second operand is B, the uniform form is `RUR` and the immediate form is `RIR` — the
mirror of FADD's `RRU`/`RRI`.

The dumped sm120 encoding has the register (`fmul__RRR_RR`, 0x220), Sb-immediate
(`fmul__RIR_RI`, 0x820) and uniform-register (`fmul__RUR_RU`, 0x1c20) forms — 3 CLASS.  The
sm_90 dump's const-bank classes (`fmul__RCR_RC`, `fmul__RCxR_RCx`) are absent from the sm_120
dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 268/268 cases OK for `FMUL` against the model
  `fma32(a, b, +0)` with the exact-zero sign forced to the product sign: one rounding of the
  exact 48-bit product, RN/RM/RP/RZ per IEEE 754-2019 4.3.3
  ([`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Verified (SM120 bit-level verification,
  2026-08)).
- **RTX 5090** — the zero-sign rule differs from FMA: FMUL keeps the *product* sign for a ±0
  result (`-2*+0 = -0`, `+0*-0 = -0`, `-0*-0 = +0`) in every rounding mode, so the
  `fma32(a,b,+0)` shortcut has to be corrected for it.
- **RTX 5090** — `.scale` is exact power-of-2 scaling of the result (M2/M4/M8 ×2/×4/×8,
  D2/D4/D8 ÷2/÷4/÷8) with no rounding introduced (`FMUL.D2 1*2 → 1.0`); `.FMZ` behaves as
  `.FTZ` (flushes denormal inputs and result); NaN canonicalizes to `0x7fffffff`.
- **RTX 5090** — forwarding and throughput are shared with FADD: gap 2 to all four consumer
  leaves with gap 1 stale ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite
  operations); the FP32 FMA-Lite body accepts at least 1 inst/clock when RF reads permit
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § FP32 lighter pipe) and its
  homogeneous admission exposes 5 effective outstanding credits per subcore
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: which PTX construct produces `D2/D4/D8/M2/M4/M8`, and the const-bank
  forms, which the sm_120 dump does not carry
  ([`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RC`, `RCxR_RCx`.

sm_90-only encodings: `0x1a20`, `0xa20`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `FMUL` 6× |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `FMUL` 5× |
| architecture note | [`sm100/arch/b200_fixed_forwarding.md`](../../sm100/arch/b200_fixed_forwarding.md) | mentions `FMUL` 4× |
| decoder | [`tools/decode_fmul.py`](../../../tools/decode_fmul.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fmul_fadd.py`](../../../tests/asm_construct/test_fmul_fadd.py) | exercises the instruction (presence only) |
| test / probe | [`tests/fmul_test.cu`](../../../tests/fmul_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_issue_to_use.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fmalite_early_burst.py`](../../../tests/asm_construct/probe_fmalite_early_burst.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fmul__RIR_RI` | `0x820` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Scale("noscale"):scale /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra :Sb` |
| `fmul__RRR_RR` | `0x220` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Scale("noscale"):scale /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :Rb` |
| `fmul__RUR_RU` | `0x1c20` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Scale("noscale"):scale /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FMUL_Imm`, ``SIDL_NAMES@FMUL_Rb`, ``SIDL_NAMES@FMUL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fmul__RIR_RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [86:84] | `cop` | 3 | `scale` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fmul__RIR_RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `fmul__RIR_RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid scale field value |
| `fmul__RIR_RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmul__RIR_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmul__RIR_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmul__RIR_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmul__RRR_RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `fmul__RRR_RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid scale field value |
| `fmul__RRR_RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmul__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmul__RRR_RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fmul__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fmul__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fmul__RUR_RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `fmul__RUR_RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid scale field value |
| `fmul__RUR_RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fmul__RUR_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fmul__RUR_RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fmul__RUR_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fmul__RUR_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
