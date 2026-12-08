# FCHK — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FCHK` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x302`, `0x902`, `0x1d02`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

FP32 fast-division safety pre-check on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): `FCHK Pu, [-][||]Ra, [-][||]Rb` tests whether the `MUFU.RCP` + Newton-Raphson fast path for `Ra / Rb` can produce a correctly rounded quotient.  Sets regular predicate `Pu = 1` when the operands or quotient fall outside the safe window (so `@!Pu BRA` skips the software slow path).  Sign/negate/abs modifiers fold into the magnitude check and do not alter `Pu`.  On `sm_120`, constant-bank forms (`RCR`, `RCxR`) are removed, leaving `RR`, `RI`, and `RU`.

## Measured behaviour

- **Exact 6-condition fire map (GB202, sm_120):** 41 checks in [`tests/asm_construct/test_fchk.py`](../../../tests/asm_construct/test_fchk.py) confirm `Pu = 1` iff any of: (1) `Ra` or `Rb` is NaN, ±Inf, ±0, or denormal; (2) `|Ra| < 2^-102` (biased exp `< 25`); (3) `|Rb| < 2^-125` (biased exp `< 2`); (4) `|Rb| ≥ 2^125` (biased exp `> 251`); (5) `|Ra / Rb| < 2^-125`; or (6) `|Ra / Rb| ≥ 2^127`.  Sign, `[-]`, and `[||]` modifiers leave `Pu` invariant.  ([`sm90/instr/fchk.md`](../../sm90/instr/fchk.md), [`tools/decode_fchk.py`](../../../tools/decode_fchk.py).)
- **Decoupled scoreboard (GB202, sm_120):** dispatched to `VQ_MUFU` on `mio_pipe`; consumers of `Pu` must wait on the write scoreboard.  ([`sm90/instr/fchk.md`](../../sm90/instr/fchk.md).)
- **Automatic scheduling in causal-conv1d forward (RTX 5090, GB202, sm_120):** the selected fp16 convolution kernel contains eight `FCHK.DIVIDE` sites. Native ptxas uses `wr=SB1, rd=7, stall=1` for all eight; the solver chooses write boards SB2/SB3 and safe input-release boards SB1/SB3/SB4, all with `stall=1`. Forward output remains bit-identical to native over four launches. The instruction therefore does not require a fixed scoreboard number. ([`causal_conv1d_schedule.md`](../causal_conv1d_schedule.md).)

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RC`, `RCxR_RCx`.

sm_90-only encodings: `0x1b02`, `0xb02`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fchk.md`](../../sm90/instr/fchk.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified fire conditions (SM120, clean hand-built ELF, 2026-08), § Verified encodings (SM120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| decoder | [`tools/decode_fchk.py`](../../../tools/decode_fchk.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fchk.py`](../../../tests/asm_construct/test_fchk.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fchk__RIR_RI` | `0x902` | `/ChkMode("DIVIDE"):mode :Pu [-] [||] :Ra :Sb` |
| `fchk__RRR_RR` | `0x302` | `/ChkMode("DIVIDE"):mode :Pu [-] [||] :Ra [-] [||] :Rb` |
| `fchk__RUR_RU` | `0x1d02` | `/ChkMode("DIVIDE"):mode :Pu [-] [||] :Ra [-] [||] :URb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@FCHK_Imm`, ``SIDL_NAMES@FCHK_Rb`, ``SIDL_NAMES@FCHK_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`fchk__RIR_RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [83:81] | `Pu` | 3 | `Pu` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fchk__RIR_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fchk__RIR_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `fchk__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fchk__RRR_RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fchk__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `fchk__RUR_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fchk__RUR_RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fchk__RUR_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
