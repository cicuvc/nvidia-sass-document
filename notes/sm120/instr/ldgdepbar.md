# LDGDEPBAR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LDGDEPBAR` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x9af`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Asynchronous copy commit-group barrier on `mio_pipe` (`ldgdepbar_`, opcode `0x9af`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`, `MEM_SCBD_TYPE=BARRIER_INST`, identical encoding on `sm_90` and `sm_120`), lowering PTX `cp.async.commit_group`:

- Takes **no register or memory operands**; its sole semantic target is the control-word write scoreboard `dst_wr_sb` (`wr=SB0..SB5`, or `7` = none).
- **Warp-scoped in-order FIFO marker:** each dynamic execution of `LDGDEPBAR[wr=SBk]` increments `SBk`'s in-flight counter by 1 at warp issue and inserts a warp-private closure marker into the warp's `LDGSTS`/LSU completion stream **behind all older `LDGSTS` issued by any lane of the warp** (never younger `LDGSTS`).  Once all older `LDGSTS` finish, the marker retires in FIFO order and decrements `SBk`.  Consumers drain `SBk` either partially via `DEPBAR.LE SBk, N` or to zero via `req={k}`.
- **Empty commits still push a FIFO record:** an `LDGDEPBAR[wr=SBk]` with no prior uncommitted `LDGSTS` still increments `SBk` by 1 and still sits in-order behind any earlier incomplete `LDGSTS` (cannot bypass older groups).
- **Guard predicate `@Pg` is ignored:** `LDGDEPBAR` is warp-unconditional — even `@!PT` or a dynamically all-false `@P1` still increments `SBk` and injects a FIFO marker (and `DEPBAR.LE` likewise ignores `@Pg`).
- **Warp-divergence count expansion:** `LDGDEPBAR` is not deduplicated by static PC or `BSSY` mask; every dynamic converged subset that executes it appends 1 group record to `SBk` (so `N`-way divergence through one static `LDGDEPBAR` creates `N` in-flight groups, up to 32, matching NVIDIA US12118382B2).  Reconverging with `BSYNC` before `LDGDEPBAR` collapses it back to 1.

## Measured behaviour

- **Empty commits & program-order FIFO (RTX 5090, GB202, sm_120):** an `LDGDEPBAR[wr=SB0]` alone retires in 45 cycles (`DEPBAR.LE SB0, 0`, no hang); behind 1 slow `LDGSTS` group, `+1` empty `LDGDEPBAR` requires `LE 2` to pass immediately (`LE 1` still waits 628 cycles), and `+3` empty `LDGDEPBAR`s require `LE 4` (`LE 3` waits 614 cycles).  An `LDGDEPBAR` issued *before* slow `LDGSTS` finishes in 17 cycles with stale `0xdead0000`, confirming only older copies are bound.  Waiting via `req={0}` on `NOP` waits 636 cycles and observes `0xcafebabe`, identical to `DEPBAR.LE SB0, 0`.  ([`tests/asm_construct/probe_ldgdepbar_semantics.py`](../../../tests/asm_construct/probe_ldgdepbar_semantics.py).)
- **Guard predicate `@Pg` ignored on both `LDGDEPBAR` and `DEPBAR.LE` (RTX 5090, GB202, sm_120):** behind 1 slow group, both `@!PT LDGDEPBAR[wr=SB0]` and dynamically all-false `@P1 LDGDEPBAR[wr=SB0]` still increment `SB0` (`LE 1` waits 626 cycles, `LE 2` passes in 10 cycles); likewise `@!PT` and all-false `@P1 DEPBAR.LE SB0, 0` still stall 633 cycles.  ([`tests/asm_construct/probe_ldgdepbar_semantics.py`](../../../tests/asm_construct/probe_ldgdepbar_semantics.py).)
- **Cross-lane binding, divergent count multiplication & multi-SB ordering (RTX 5090, GB202, sm_120):** `@P0 LDGSTS` (lanes 0..15) followed by `@!P0 LDGDEPBAR[wr=SB0]` (lanes 16..31) binds lanes 0..15's copy (`LE 0` waits 490 cycles, `L0=0xcafebabe`, `L16=0xdead0000`).  One converged `LDGSTS` followed by 2-way divergent `LDGDEPBAR[wr=SB0]` creates 2 groups (`LE 1` waits 581 cycles, `LE 2` passes in 10 cycles); 2/4/8-way divergent funnels create 2/4/8 groups while `BSYNC` before `LDGDEPBAR` collapses back to 1.  Splitting `@P0 LDGDEPBAR[SB0]` then `@!P0 LDGDEPBAR[SB1]` causes *both* `SB0` (626 cycles) and `SB1` (627 cycles) to wait for the older `LDGSTS`, and `LDGDEPBAR[wr=SB7]` before `LDGDEPBAR[wr=SB0]` does not clear older copies (`SB0` still waits 628 cycles).  ([`tests/asm_construct/probe_ldgdepbar_semantics.py`](../../../tests/asm_construct/probe_ldgdepbar_semantics.py), [`sm90/instr/ldgsts.md`](../../sm90/instr/ldgsts.md), [`sm90/instr/depbar.md`](../../sm90/instr/depbar.md).)
- **Per-warp, per-SB credit capacity (GB202, sm_120):** 54 simultaneously committed incomplete groups per warp per scoreboard domain (`SB0` and `SB1` independently hold 54 each, 108 combined; 55th on one SB stalls until group 0 closes), warp-private across subcores.  ([`sm90/instr/ldgsts.md`](../../sm90/instr/ldgsts.md), [`sm90/instr/depbar.md`](../../sm90/instr/depbar.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `LDGDEPBAR` 4× |
| architecture note | [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) | mentions `LDGDEPBAR` 2× |
| architecture note | [`sm90/arch/wgmma.md`](../../sm90/arch/wgmma.md) | mentions `LDGDEPBAR` 2× |
| test / probe | [`tests/asm_construct/probe_ldgdepbar_semantics.py`](../../../tests/asm_construct/probe_ldgdepbar_semantics.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ldgsts_divergent_commit.py`](../../../tests/asm_construct/probe_ldgsts_divergent_commit.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ldgsts_group_depth.py`](../../../tests/asm_construct/probe_ldgsts_group_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ldgsts_group_order.py`](../../../tests/asm_construct/probe_ldgsts_group_order.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ldgdepbar_` | `0x9af` | `-` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_LDGDEPBAR` |

## Encoding

Bit map of the first layout (`ldgdepbar_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ldgdepbar_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `LDGDEPBAR`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
