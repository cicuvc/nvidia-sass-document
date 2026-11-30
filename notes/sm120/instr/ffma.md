# FFMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FFMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x223`, `0x423`, `0x823`, `0x1c23`, `0x1e23`, **5 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 fused multiply-add:** `Rd = Ra * Rb + Rc`.  The 48-bit product participates in a
single rounding with the addend, so `FFMA` is not `FMUL` + `FADD` (proved on the sm_120 part
below).  Every source accepts the negate `-` and absolute `||` modifiers; `RZ` reads as
+0.0 and writing `RZ` discards the result.

The dumped sm_120 encoding has the register (`RRR`), `Sc`-immediate (`RRI`), `Sb`-immediate
(`RIR`) and uniform-register (`RUR`, `RRU`) forms.  Modifier fields: `rnd` [79:78] =
RN/RM/RP/RZ, `sat` [77], `fmz` [80],[76] = plain / `FMZ` / `FTZ`; a disallowed
`fmz`/`rnd` combination raises `ILLEGAL_INSTR_ENCODING_ERROR`.  The sm_90 const-bank forms
(`RRC`, `RRCx`, `RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the rounding model is bit-exact at
  `tests/asm_construct/test_ffma.py` + `fma_ref.py`: 160/160 cases (120 random vectors ×
  RN/RM/RP/RZ/FTZ plus 40 structured), cross-checked against a Fraction-based rounder over
  20k vectors per mode ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Verified (SM120
  bit-level verification) → rounding modes).
- **RTX 5090** — ties go to the even mantissa; overflow gives ±inf under RN/RP but clamps
  to ±max-finite under RM/RZ; exact cancellation `a*b == -c` gives `+0`, except **`-0`
  under RM**; underflow below the denormal grid gives `+0` even without `.FTZ`.
- **RTX 5090** — fusion is real: `a = b = 2^23+1`, `c = 2^22` rounds to `0x56800003` as one
  rounding but to `0x56800002` as `FMUL`+`FADD`, 1 ULP apart.
- **RTX 5090** — plain FFMA preserves denormal inputs *and* results; `.FTZ` flushes the
  three denormal inputs and the subnormal result sign-preserving; **`.FMZ` is not `.FTZ`**:
  denormal multiply inputs flush to **+0** (sign-neutral), the denormal addend flushes
  sign-preserving, and a subnormal *product* stays uncollapsed in the fused sum.
- **RTX 5090** — every NaN-producing input (payload/sign NaN, `inf*0`, `inf + -inf`)
  returns the canonical `0x7fffffff`, not `0x7fc00000`.
- **RTX 5090** — dependent chain ≈ 5.44 cycles (the consumer waits the write scoreboard);
  independent throughput 6.18 cycles/op, identical to the NOP baseline, i.e. FFMA adds no
  marginal cost over the single-warp issue floor ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md)
  § Empirical latency & throughput).  For cross-instruction forwarding, the whole FP32
  FMA-Lite producer set reaches every scalar consumer leaf at gap 2, and gap 1 still reads
  the old destination ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite
  operations).
- **Not measured on the sm_120 part**: `.reuse` (needs a paired consumer) and the sm_90
  const-bank forms.  `FFMA.RZ` needed an assembler lexer fix (`RZ` was read as a register
  token), so pre-fix tooling cannot assemble that spelling.

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **5** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x1623`, `0x1a23`, `0x623`, `0xa23`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Empirical latency & throughput (SM120, 2026-08), § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08-17` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `FFMA` 54× |
| architecture note | [`sm89/scalar_math_pipelines.md`](../../sm89/scalar_math_pipelines.md) | mentions `FFMA` 43× |
| architecture note | [`sm90/arch/register_bandwidth.md`](../../sm90/arch/register_bandwidth.md) | mentions `FFMA` 30× |
| decoder | [`tools/decode_ffma.py`](../../../tools/decode_ffma.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_ffma2_sm120.py`](../../../tests/asm_construct/probe_ffma2_sm120.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ffma_iadd_raw.py`](../../../tests/asm_construct/probe_ffma_iadd_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ffma.py`](../../../tests/asm_construct/test_ffma.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ffma_throughput.py`](../../../tests/asm_construct/test_ffma_throughput.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ffma__RIR_RIR` | `0x823` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra :Sb [-] [||] :Rc` |
| `ffma__RRI_RRI` | `0x423` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :Rb :Sc` |
| `ffma__RRR_RRR` | `0x223` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :Rb [-] [||] :Rc` |
| `ffma__RRU_RRU` | `0x1e23` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :Rb [-] [||] :URc` |
| `ffma__RUR_RUR` | `0x1c23` | `/FMZ_hfma2("nofmz_hfma2"):fmz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :URb [-] [||] :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FFMA_Imm_Rc`, ``SIDL_NAMES@FFMA_Rb_Imm`, ``SIDL_NAMES@FFMA_Rb_Rc`, ``SIDL_NAMES@FFMA_Rb_URc`, ``SIDL_NAMES@FFMA_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ffma__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [74:74] | `watch` | 1 | Rc@absolute |
| [75:75] | `sz` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ffma__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma__RIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma__RIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `ffma__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `ffma__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `ffma__RRI_RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma__RRI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma__RRI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma__RRI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `ffma__RRI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `ffma__RRI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `ffma__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `ffma__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `ffma__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `ffma__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `ffma__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `ffma__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ffma__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `ffma__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `ffma__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ffma__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `ffma__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `ffma__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
