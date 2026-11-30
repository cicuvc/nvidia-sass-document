# UTMACMDFLUSH — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMACMDFLUSH` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x9b7`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Bulk-async-group commit / TMA command-queue flush** — the SASS lowering of PTX `cp.async.bulk.commit_group`:
it closes the current bulk-async group, binding every bulk TMA op issued since the previous commit
(`UTMASTG`, `UTMAREDG`, `UBLKCP.G.S`, `UBLKRED.G.S`, multimem bulk) into one countable group on a completion
scoreboard.  It is the bulk/TMA analogue of `LDGDEPBAR` (the `cp.async` commit point), drained by the same
`DEPBAR.LE`.  Opcode `0x9b7`, pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, compute-only
(`SHADER_TYPE==CS`).

It takes **no operands** — only an optional predicate — and has no source or destination registers
(`ISRC_*`/`IDEST_SIZE` all 0); the whole effect is on the TMA command queue and group counter.  The
interesting asymmetry against `LDGDEPBAR`: `dst_wr_sb` is **pinned to `*7` in the encoding** (a fixed star,
not `VarLatOperandEnc(wr)`), so the group counter is not selected per instruction — the commit implicitly
counts on the fixed TMA group scoreboard, *observed* as SB0, which is why the paired wait is always
`DEPBAR.LE SB0, 0` even though the store that precedes it claims `rd_sb=1`.  That matches its type declaring
only a *read*-scoreboard role.  The same 16 bytes appear regardless of which bulk op precedes it
(`src_rel_sb=0`, `dst_wr_sb=7`, `req_bit_set=0x0`, `Pg=UPT`).

The sm_120 dump keeps one CLASS with no operands, so the shape is unchanged, but it re-homes the op on its own queue —
`VIRTUAL_QUEUE` `$VQ_TMA_CMD_FLUSH` instead of the sm_90 note's `VQ_TMA_UNORDERED_WR` (35) — and declares `MEM_SCBD` =
`SOURCE_RD`, both of which point at the command-flush path rather than the unordered write path.

## Measured behaviour

No measurement isolates the flush itself — no probe times `UTMACMDFLUSH` alone, and the sm_90 note records no probe of
its own ([`sm90/instr/utmacmdflush.md`](../../sm90/instr/utmacmdflush.md) § Evidence).

- **RTX 5090 (GB202, sm_120)** — its role is measured indirectly in every store-direction flow:
  `tests/asm_construct/test_utmastg.py`, [`test_utmaredg.py`](../../../tests/asm_construct/test_utmaredg.py) and
  [`test_ublkred.py`](../../../tests/asm_construct/test_ublkred.py) all complete with `UTMACMDFLUSH` → `DEPBAR.LE SB0,
  0x0`, and the hand-built store kernels return correct data only through that pair (the bulk-group drain, not a write
  scoreboard, is what retires the op).
- **RTX 5090** — the store-direction outstanding probe measures completion *through* this pair: descriptor-hit
  `UTMASTG` reaches a 929-cycle saturated tail at 4 KiB and an end-to-end time of ≈`50 + total_bytes/32` cycles at 64
  commands ([`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) § Tensor-mode S2G), so the commit is on the
  critical path of every bulk-group wait but never separated from it.
- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — the encoding is invariant across test cubins (`Lo64
  0x00000000000079b7`, `Hi64 0x0001e20000000000`) after `UTMASTG`, after `UTMAREDG` and after the multimem bulk form;
  the sm_120 dump prints the same 12-bit opcode field value `0x9b7`.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmacmdflush.md`](../../sm90/instr/utmacmdflush.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (multiple test cubins, sm_90a, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) | mentions `UTMACMDFLUSH` 7× |
| architecture note | [`sm100/instr/fabric.md`](../../sm100/instr/fabric.md) | mentions `UTMACMDFLUSH` 6× |
| architecture note | [`sm100/instr/utmacmdflush.md`](../../sm100/instr/utmacmdflush.md) | mentions `UTMACMDFLUSH` 3× |
| test / probe | [`tests/asm_construct/probe_sm100_utchmma_sttm_rmw.py`](../../../tests/asm_construct/probe_sm100_utchmma_sttm_rmw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_duplex.py`](../../../tests/asm_construct/probe_ublkcp_duplex.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_hgmma_interaction.py`](../../../tests/asm_construct/probe_ublkcp_hgmma_interaction.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_min.py`](../../../tests/asm_construct/probe_ublkcp_min.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmacmdflush_` | `0x9b7` | `-` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `MEM_SCBD` | `SOURCE_RD` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMACMDFLUSH` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_CMD_FLUSH` |

## Encoding

Bit map of the first layout (`utmacmdflush_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `utmacmdflush_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmacmdflush_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
