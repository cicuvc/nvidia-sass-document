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
