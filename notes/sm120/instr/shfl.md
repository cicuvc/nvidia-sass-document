# SHFL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SHFL` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x389`, `0x589`, `0x989`, `0xf89`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Warp-wide 32-bit cross-lane register exchange on `mio_pipe` (`MIO_SLOW_OPS`, `VIRTUAL_QUEUE=$VQ_AGU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`), lowering PTX `shfl.sync`: `SHFL.{IDX,UP,DOWN,BFLY} Pu, Rd, Ra, b, c`.

- Modes (`shflmd[59:58]`): `IDX` (0, absolute lane), `UP` (1, `lane - delta`), `DOWN` (2, `lane + delta`), `BFLY` (3, `lane ^ mask`).
- Bound `c` packs `segmask = 32 - width` in `[12:8]` and `clamp` in `[4:0]` (`0x1f` for `IDX`/`DOWN`/`BFLY`, `0` / `RZ` for `UP`).  Out-of-range lanes keep their own `Ra`; `Pu` receives the segment-bounds predicate.
- PTX `membermask` is dropped (operates on the hardware active-lane mask); 64-bit shuffles split into two 32-bit `SHFL` instructions.  Encoding is identical between `sm_90` and `sm_120` (4 CLASS variants: `0x389`/`0x589`/`0x989`/`0xf89`).

## Measured behaviour

- **All four modes & `Pu` bounds predicate (GB202, sm_120):** verified `IDX` (`src=5`), `UP` (`delta=4`, `bound=RZ`), `DOWN` (`delta=4`, `bound=0x1f`), and `BFLY` (`mask=4`, `bound=0x1f`); out-of-range lanes retain own `Ra` and clear `Pu`, while using `0x1f` on `UP` turns it into an identity no-op.  ([`sm90/instr/shfl.md`](../../sm90/instr/shfl.md), [`tests/asm_construct/test_shfl.py`](../../../tests/asm_construct/test_shfl.py).)
- **Diverged-warp `Pu` semantics (RTX 5090, GB202, sm_120):** `Pu` tests **segment bounds only**, NOT source-lane activity — under `@P1 SHFL.IDX P0, R10, R2, 0x5, 0x1f` with only even lanes active (lane 5 predicated off), active even lanes still get `Pu = 1` and read `0` from inactive lane 5.  ([`sm90/instr/shfl.md`](../../sm90/instr/shfl.md), [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py).)
- **Decoupled scoreboard & cross-pipe `Pu` delay (GB202, sm_120):** `Rd` requires write-scoreboard (`wr`/`req`) protection; cross-pipe `Pu` (`mio_pipe → int_pipe`) requires ~16 NOPs if read unguarded by `@P`.  ([`sm90/instr/shfl.md`](../../sm90/instr/shfl.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/shfl.md`](../../sm90/instr/shfl.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified PTX→SASS), § Verified encodings (sm_90, CUDA 13.1), § Verified: silicon-verified modes + Pu + scoreboard (SM120, 2026-08) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| architecture note | [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md) | mentions `SHFL` 53× |
| architecture note | [`sm90/arch/wgmma.md`](../../sm90/arch/wgmma.md) | mentions `SHFL` 25× |
| architecture note | [`sm90/arch/h800_mio_queue_topology.md`](../../sm90/arch/h800_mio_queue_topology.md) | mentions `SHFL` 17× |
| decoder | [`tools/decode_shfl.py`](../../../tools/decode_shfl.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_sm100_fp64_shfl_queue.py`](../../../tests/asm_construct/probe_sm100_fp64_shfl_queue.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_shfl.py`](../../../tests/asm_construct/test_shfl.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_mio_interaction.py`](../../../tests/asm_construct/probe_hgmma_mio_interaction.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_result_forward.py`](../../../tests/asm_construct/probe_hgmma_result_forward.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `shfl__RII` | `0xf89` | `[/shflmd] :Pu :Rd :Ra *:Sb *:Sc` |
| `shfl__RIR` | `0x989` | `[/shflmd] :Pu :Rd :Ra *:Sb :Rc` |
| `shfl__RRI` | `0x589` | `[/shflmd] :Pu :Rd :Ra :Rb *:Sc` |
| `shfl__RRR` | `0x389` | `[/shflmd] :Pu :Rd :Ra :Rb :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32`, `5` |
| `ISRC_C_SIZE` | `13`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@SHFL_Imm_Imm`, ``SIDL_NAMES@SHFL_Imm_Rc`, ``SIDL_NAMES@SHFL_Rb_Imm`, ``SIDL_NAMES@SHFL_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`shfl__RII`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [59:58] | `shflmd` | 2 | `shflmd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [57:53] | `Sb` | 5 | `Sb` |
| [52:40] | `Sc` | 13 | `Sc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `shfl__RII` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shfl__RII` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shfl__RII` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `shfl__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shfl__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shfl__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `shfl__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `shfl__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shfl__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shfl__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shfl__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `shfl__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shfl__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shfl__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shfl__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `shfl__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
