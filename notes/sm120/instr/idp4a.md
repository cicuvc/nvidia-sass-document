# IDP4A — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IDP4A` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x226`, `0x1c26`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Four-element integer dot product with accumulate:** `Rd = Rc + Σ_{i=0..3} f(a.b[i])·f(b.b[i])`,
the four bytes of `Ra` and `Rb` multiplied pairwise and summed into a 32-bit result, i.e. PTX
`dp4a`.  `SrcAFmt` [73] selects U8/S8 for the A bytes, `SrcBFmt` [74] U8/S8 for the B bytes,
and [75] negates the accumulator (`-Rc`, two's complement).  `.reuse` is offered on
`Ra`/`Rb`/`Rc` and is illegal with the `?DRAIN`/`?WAITn_END_GROUP` scheduling tokens.

`IDP4A` is the 4A-only spelling: the dump fixes the mode field [77:76] to 0 and exposes no
`mode` token, so only the two format suffixes and `-Rc` vary.  On sm_120 it has two CLASSes,
register B (`0x226`) and uniform B (`0x1c26`); the sm_90 dump's const-bank forms (`0xa26`,
`0x1a26`) are absent ([`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) § Variants).  The
identical encoding is reachable through `IDP` with `.4A` on sm_120, which is the spelling the
measured code uses.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IDP.4A.U8.U8 R10, R0, R1, R2` reproduces `dp4a` and
  `IDP.4A.U8.U8 R10, R0, R1, -R2` reproduces the negated accumulator, with all four
  `<U8|S8>.<U8|S8>` format combinations passing (`A4 = 0x01234567`, `B4 = 0x81828384`,
  `c = 5`) ([`test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py)).
- **RTX 5090** — the same test offsets and compares the assembled words against ptxas sm_120
  output for every 4A variant it emits, starting at `0x00000009000b7226` for
  `IDP.4A.U8.U8`.
- **RTX 5090** — result readiness is the ordinary FMA-Heavy LO boundary: gap 2 to ALU Lite,
  FMA Lite and FMA Heavy, ALU Heavy 3 fine / 4 coarse, and the gap-2 ALU-Heavy value is
  exactly `Ra` (`0x01010101` for the probe's `IDP.4A`), an early `Ra` bypass rather than a
  dot-product intermediate ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary
  32-bit result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, nothing on ALU
  Heavy, ALU Lite or FMA Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § FMA Heavy subpipe of physical Shared FMA Heavy); the family admission figure for the
  integer dot product is about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **Not measured**: a throughput curve for the mnemonic itself (only the family figure
  above), the uniform-B CLASS, and `.reuse` interaction with the scheduling tokens.

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `C`, `CXb`.

sm_90-only encodings: `0x1a26`, `0xa26`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm100/instr/idp4a.md`](../../sm100/instr/idp4a.md) | mentions `IDP4A` 2× |
| architecture note | [`sm103/instr/idp4a.md`](../../sm103/instr/idp4a.md) | mentions `IDP4A` 2× |
| architecture note | [`sm107/instr/idp4a.md`](../../sm107/instr/idp4a.md) | mentions `IDP4A` 2× |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm90_rates.py`](../../../tests/asm_construct/probe_sm90_rates.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `idp4a__R` *(ALT)* | `0x226` | `[/SrcAFmt] [/SrcBFmt] :Rd :Ra :Rb [-] :Rc` |
| `idp4a__URb` *(ALT)* | `0x1c26` | `[/SrcAFmt] [/SrcBFmt] :Rd :Ra :URb [-] :Rc` |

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

Bit map of the first layout (`idp4a__R`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | 0 |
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
| `idp4a__R` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp4a__R` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp4a__R` | `OOR_REG_ERROR` | Register Rb is out of range |
| `idp4a__R` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp4a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `idp4a__R` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `idp4a__URb` | `OOR_REG_ERROR` | Register Rd is out of range |
| `idp4a__URb` | `OOR_REG_ERROR` | Register Ra is out of range |
| `idp4a__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `idp4a__URb` | `OOR_REG_ERROR` | Register Rc is out of range |
| `idp4a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `idp4a__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `IDP4A` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
