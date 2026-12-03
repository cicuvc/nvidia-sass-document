# MATCH — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MATCH` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x3a1`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Warp-wide value-matching on `mio_pipe` (`MIO_FAST_OPS`, `VIRTUAL_QUEUE=$VQ_UNORDERED`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`), lowering PTX `match.sync`:

- `MATCH.ANY[.U64] Rd, Ra` writes to `Rd` the 32-bit mask of active lanes whose `Ra` (or even register pair `{Ra, Ra+1}` for `.U64`) equals the current lane's value.
- `MATCH.ALL[.U64] Pu, Rd, Ra` writes the full active mask to `Rd` and sets `Pu = 1` iff all active lanes have the same value; otherwise `Rd = 0` and `Pu = 0`.
- PTX `membermask` is not encoded in SASS — `MATCH` operates strictly on the hardware active-lane mask.  Encoding is identical between `sm_90` and `sm_120` (2 CLASS variants, opcode `0x3a1`).

## Measured behaviour

- **Non-full `membermask` lowering (RTX 5090, GB202, sm_120):** `nvcc --cubin -arch=sm_120` lowers both `__match_any_sync(0x0000ffffu, v)` and `__match_all_sync(m, v, &p)` to bare `MATCH.ANY R5, R11` and `MATCH.ALL PT, R7, R11` with 0 `WARPSYNC` and no mask `AND` when control flow has not diverged; `WARPSYNC` is only needed to reconverge diverged lanes.  ([`sm90/instr/match.md`](../../sm90/instr/match.md).)
- **Encoding & decoupled scoreboard (sm_90 / sm_120):** all 4 combinations (`ANY`/`ALL` × `U32`/`U64`) share opcode `0x3a1` (`op[79]`, `sz[73]`, `Pu[83:81]`) and pass decoder verification; consumers wait on `dst_wr_sb` via `req_bit_set`.  ([`sm90/instr/match.md`](../../sm90/instr/match.md), [`tools/decode_match.py`](../../../tools/decode_match.py).)

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/match.md`](../../sm90/instr/match.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified PTX→SASS), § Verified encodings (sm_90, CUDA 13.1), § Verified: non-full membermask lowering (RTX 5090, SM120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| architecture note | [`sm90/arch/shared_bank_conflicts.md`](../../sm90/arch/shared_bank_conflicts.md) | mentions `MATCH` 3× |
| architecture note | [`sm100/arch/tcgen05_as_b_fetch_tomography.md`](../../sm100/arch/tcgen05_as_b_fetch_tomography.md) | mentions `MATCH` 2× |
| architecture note | [`sm100/arch/tcgen05_ws_collector_conflicts.md`](../../sm100/arch/tcgen05_ws_collector_conflicts.md) | mentions `MATCH` 2× |
| decoder | [`tools/decode_match.py`](../../../tools/decode_match.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_clmad.py`](../../../tools/decode_clmad.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_f2fp.py`](../../../tools/decode_f2fp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_ffma2_sm120.py`](../../../tests/asm_construct/probe_ffma2_sm120.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_perwarp_desc.py`](../../../tests/asm_construct/probe_hgmma_perwarp_desc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_lmem_transform.py`](../../../tests/asm_construct/probe_lmem_transform.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_fp64_cross_subcore.py`](../../../tests/asm_construct/probe_sm100_fp64_cross_subcore.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `match__ALL` | `0x3a1` | `[/op] /MATCH_SZ("U32"):sz :Pu :Rd :Ra` |
| `match__ANY` | `0x3a1` | `[/op] /MATCH_SZ("U32"):sz :Rd :Ra` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32 + ((sz==`MATCH_SZ@U64))*32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32 + ((sz==`MATCH_SZ@U64))*32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_UNORDERED` |

## Encoding

Bit map of the first layout (`match__ALL`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:79] | `op` | 1 | *op |
| [73:73] | `sz` | 1 | `sz` |
| [83:81] | `Pu` | 3 | `Pu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `match__ALL` | `OOR_REG_ERROR` | Register Rd is out of range |
| `match__ALL` | `OOR_REG_ERROR` | Register Ra is out of range |
| `match__ALL` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `match__ALL` | `OOR_REG_ERROR` | Register is out of range |
| `match__ALL` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `match__ANY` | `OOR_REG_ERROR` | Register Rd is out of range |
| `match__ANY` | `OOR_REG_ERROR` | Register Ra is out of range |
| `match__ANY` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `match__ANY` | `OOR_REG_ERROR` | Register is out of range |
| `match__ANY` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |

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
