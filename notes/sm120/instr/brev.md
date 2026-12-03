# BREV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`BREV` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x301`, `0x901`, `0x1d01`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

32-bit bit-reversal on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): `Rd = bit_reverse(Rb)`, mapping bit `i` to bit `31 - i`.  Single-function instruction with no `[~]` or format modifiers.  On `sm_120`, the constant-bank operand forms (`RCR`, `RCxR`) are removed relative to `sm_90`, leaving `RRR`, `RIR`, and `RUR`.

## Measured behaviour

- **Bit-exact reversal (GB202, sm_120):** `BREV Rd, Rb` reverses all 32 bits (`0x1 → 0x80000000`, `0x80000000 → 0x1`, `0xFFFF0000 → 0x0000FFFF`, `0x55555555 → 0xAAAAAAAA`, `0x12345678 → 0x1E6A2C48`).  `ptxas` emits `BREV` for PTX `brev` / `__brev`.  ([`sm90/instr/brev.md`](../../sm90/instr/brev.md), [`tests/asm_construct/test_brev_flo_popc.py`](../../../tests/asm_construct/test_brev_flo_popc.py).)
- **Decoupled scoreboard discipline (GB202, sm_120):** executes on `mio_pipe` (`VQ_MUFU`), so consumers must wait on the producer's write scoreboard (`dst_wr_sb` via `req_bit_set`) rather than relying on a fixed stall count.  ([`sm90/instr/brev.md`](../../sm90/instr/brev.md).)

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1b01`, `0xb01`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/brev.md`](../../sm90/instr/brev.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| decoder | [`tools/decode_brev_flo_popc.py`](../../../tools/decode_brev_flo_popc.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_bitops.py`](../../../tools/decode_bitops.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_brev_flo_popc.py`](../../../tests/asm_construct/test_brev_flo_popc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ubrev.py`](../../../tests/asm_construct/test_ubrev.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `brev__RRR_RRR` | `0x301` | `:Rd :Rb` |
| `brev__RUR_RUR` | `0x1d01` | `:Rd :URb` |
| `brev__RuIR_RIR` | `0x901` | `:Rd *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@BREV_Imm`, ``SIDL_NAMES@BREV_Rb`, ``SIDL_NAMES@BREV_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`brev__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `brev__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `brev__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `brev__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `brev__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `brev__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `brev__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `brev__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `brev__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
