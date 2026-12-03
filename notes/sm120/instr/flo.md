# FLO — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FLO` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x300`, `0x900`, `0x1d00`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Find-leading-one on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`), lowering PTX `bfind` (`FLO.U32` = `bfind.u32`, `FLO` = `bfind.s32`, `.SH` = `bfind.shiftamt.*`):

- `FLO.U32 Rd, Pu, [~]Rb` returns the 0-based MSB index (`0..31`) of the highest set bit in `[~]Rb`, or `0xFFFFFFFF` if the input is `0`.
- `FLO` (signed `S32`) returns the MSB index of the highest bit differing from the sign bit (for negative inputs, the MSB of `~Rb`), or `0xFFFFFFFF` for `0` and `0xFFFFFFFF`.
- `.SH` returns the shift amount (`clz(Rb)` for `U32`, `clz(~Rb)` for negative `S32`), or `0xFFFFFFFF` in degenerate cases.
- Predicate output `Pu` is `1` when a bit was found and `0` in degenerate cases (`Rd == 0xFFFFFFFF`).  On `sm_120`, constant-bank forms (`RCR`, `RCxR`) are removed, leaving `RRR`, `RIR`, and `RUR`.

## Measured behaviour

- **Bit-exact `bfind` semantics & `Pu` flag (GB202, sm_120):** verified across `FLO.U32`, `FLO` (`S32`), `FLO.U32.SH`, `FLO.SH`, and `[~]` inversion.  `Pu = 1` iff a bit is found (`Rd != 0xFFFFFFFF`); both `0` and `0xFFFFFFFF` clear `Pu` in signed mode.  ([`sm90/instr/flo.md`](../../sm90/instr/flo.md), [`tests/asm_construct/test_brev_flo_popc.py`](../../../tests/asm_construct/test_brev_flo_popc.py), [`tools/decode_brev_flo_popc.py`](../../../tools/decode_brev_flo_popc.py).)
- **Decoupled scoreboard & predicate latency (GB202, sm_120):** `Rd` requires write-scoreboard (`wr`/`req`) protection; the cross-pipe `Pu` predicate (`mio_pipe → int_pipe`) requires ~20 cycles/NOPs of spacing before an `@P` consumer if unguarded.  ([`sm90/instr/flo.md`](../../sm90/instr/flo.md).)

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1b00`, `0xb00`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/flo.md`](../../sm90/instr/flo.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| architecture note | [`DEVICE_PRINT.md`](../../DEVICE_PRINT.md) | mentions `FLO` 1× |
| decoder | [`tools/decode_brev_flo_popc.py`](../../../tools/decode_brev_flo_popc.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_bitops.py`](../../../tools/decode_bitops.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_brev_flo_popc.py`](../../../tests/asm_construct/test_brev_flo_popc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_uflo.py`](../../../tests/asm_construct/test_uflo.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_sassdbg_m8.py`](../../../tests/asm_construct/test_sassdbg_m8.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `flo__RRR_RRR` | `0x300` | `/FMT("S32"):fmt /SH("nosh"):sh :Rd :Pu [~] :Rb` |
| `flo__RUR_RUR` | `0x1d00` | `/FMT("S32"):fmt /SH("nosh"):sh :Rd :Pu [~] :URb` |
| `flo__RuIR_RIR` | `0x900` | `/FMT("S32"):fmt /SH("nosh"):sh :Rd :Pu *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@FLO_Imm`, ``SIDL_NAMES@FLO_Rb`, ``SIDL_NAMES@FLO_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`flo__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | `sh` |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [39:32] | `Rb` | 8 | `Rb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@invert |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `flo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `flo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `flo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `flo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `flo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `flo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `flo__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `flo__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
