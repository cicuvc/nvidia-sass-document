# IDP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IDP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x226`, `0x1c26`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer dot product with accumulate:** `Rd = Rc + Σ_i f(A_i)·f(B_i)` over packed sub-word
elements.  `.4A` multiplies four byte pairs; `.2A.LO`/`.2A.HI` read `Ra` as two 16-bit
elements and `Rb` as four 8-bit elements, taking `b[0:1]` for `.LO` and `b[2:3]` for `.HI` —
PTX `dp4a`/`dp2a` in one fixed-latency instruction.

The sm_120 dump carries four CLASSes — `idp_2a__R`, `idp_2a__URb`, `idp_4a__R`,
`idp_4a__URb` — on one opcode pair: `0x226` with a register B operand, `0x1c26` with a
uniform one.  The `mode` field [77:76] selects 4A (0), 2A.LO (1) or 2A.HI (3); `SrcAFmt` [73]
is U8/S8 in 4A mode and U16/S16 in 2A mode, `SrcBFmt` [74] is always U8/S8, and [75] negates
the accumulator (`-Rc`, i.e. two's-complement negation of the addend).  `.reuse` exists on
`Ra`/`Rb`/`Rc` and is illegal together with the `?DRAIN`/`?WAITn_END_GROUP` scheduling
tokens, as the dump's condition rows state.  The const-bank forms of the sm_90 dump
(`0xa26`, `0x1a26`, documented there under `IDP4A`) are absent here
([`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the semantics are PTX `dp4a`/`dp2a`: measured in a
  hand-built ELF against Python references, with all four 4A format combinations, the `-Rc`
  accumulator negation and three 2A combinations passing
  (`A4 = 0x01234567`, `B4 = 0x81828384`, `c = 5`)
  ([`test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py)).
- **RTX 5090** — the same test's offline check byte-matches ptxas sm_120 output for all seven
  dot-product variants it assembles (`0x00000009000b7226` for `IDP.4A.U8.U8`), so the
  encodings above are the compiler's own.
- **RTX 5090** — both 2A modes accumulate `Rc`: `.LO` and `.HI` were verified with `c = 1`,
  so the `.HI` result is not an expansion-only value.
- **RTX 5090** — result readiness is the ordinary FMA-Heavy LO boundary: gap 2 to ALU Lite,
  FMA Lite and FMA Heavy, ALU Heavy 3 fine / 4 coarse, and at gap 2 ALU Heavy reads exactly
  `Ra` (`0x01010101` for `IDP.4A`, `0x00010001` for `IDP.2A`) — an early `Ra` bypass, not a
  dot-product intermediate ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit
  result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, with no activity on
  ALU Heavy, ALU Lite or FMA Lite
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Heavy subpipe of
  physical Shared FMA Heavy); the family admission figure for `IDP` is about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **Not measured**: a throughput curve for `IDP` on its own (only the family figure above),
  the uniform-B CLASSes, and `.reuse` interaction with the scheduling tokens.

## sm_90 ↔ sm_120

Present in both dumps: **8** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `C`, `CXb`.

sm_90-only encodings: `0x1a26`, `0xa26`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/idp.md`](../../sm90/instr/idp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm100/instr/idp.md`](../../sm100/instr/idp.md) | mentions `IDP` 2× |
| architecture note | [`sm103/instr/idp.md`](../../sm103/instr/idp.md) | mentions `IDP` 2× |
| architecture note | [`sm107/instr/idp.md`](../../sm107/instr/idp.md) | mentions `IDP` 2× |
| test / probe | [`tests/asm_construct/test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `idp_2a__R` | `0x226` | `[/mode] [/SrcAFmt] [/SrcBFmt] :Rd :Ra :Rb [-] :Rc` |
| `idp_2a__URb` | `0x1c26` | `[/mode] [/SrcAFmt] [/SrcBFmt] :Rd :Ra :URb [-] :Rc` |
| `idp_4a__R` | `0x226` | `[/mode] [/SrcAFmt] [/SrcBFmt] :Rd :Ra :Rb [-] :Rc` |
| `idp_4a__URb` | `0x1c26` | `[/mode] [/SrcAFmt] [/SrcBFmt] :Rd :Ra :URb [-] :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IDP_Rb`, ``SIDL_NAMES@IDP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`idp_2a__R`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | *mode |
| [73:73] | `sz` | 1 | `SrcAFmt` |
| [74:74] | `watch` | 1 | `SrcBFmt` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [75:75] | `sz` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `idp_2a__R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp_2a__R` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp_2a__R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `idp_2a__R` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp_2a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `idp_2a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `idp_2a__URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp_2a__URb` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp_2a__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `idp_2a__URb` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp_2a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `idp_2a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `idp_4a__R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp_4a__R` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp_4a__R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `idp_4a__R` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp_4a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `idp_4a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `idp_4a__URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp_4a__URb` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp_4a__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `idp_4a__URb` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp_4a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `idp_4a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
