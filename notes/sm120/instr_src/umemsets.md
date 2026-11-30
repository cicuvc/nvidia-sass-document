## Semantics

**Bulk shared-memory zero-fill (PTX `st.bulk`):** `UMEMSETS.64 [URa + URa_offset], URb, URc`
zeroes the shared region starting at the uniform address `URa + URa_offset` for `URc * 8` bytes;
`URb` must be **`URZ`** — the dump's `ZeroUniformRegister` operand, `0xff` in the 8-bit field,
which is what pins the fill value at zero
([`sm100/instr/umemsets.md`](../../sm100/instr/umemsets.md) § Semantics, § Bit layout).

1 CLASS in the sm120 dump (`umemsets_`, opcode `0x13cb`).  `ISRC_B_SIZE` is 64, `ISRC_A_SIZE`
and `ISRC_C_SIZE` are 32, the type is `INST_TYPE_DECOUPLED_RD_SCBD` and the queue is `$VQ_AGU` —
the AGU unordered queue shared with global stores and atomics, not TMA or the TC queue.
`MIN_WAIT_NEEDED` is 1, `dst_wr_sb` is fixed 7 and `src_rel_sb` is active, i.e. a read scoreboard
is released once the memory-set has completed rather than a register result; the dump restricts
it to CS/Trap shaders.

ptxas emits it for `st.bulk.shared::cta [dst], n, 0` as `UMEMSETS.64 [UR5], URZ, UR4`, preceded
by `USHF.R.U32.HI UR4, URZ, 0x3, UR4` to compute `n>>3` (sm_100a, CUDA 13.3 capture,
[`sm100/instr/umemsets.md`](../../sm100/instr/umemsets.md) § Verified encoding).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — queueing 1, 2, 4, 8 or 16 full-64-KiB `UMEMSETS` operations and
  then executing `ACQSHMINIT` added only one issue cycle; at 32 operations the `UMEMSETS` stream
  back-pressured for about 15.4K cycles while `ACQSHMINIT` still added one, so the companion
  instruction does not drain the ordinary `$VQ_AGU` `UMEMSETS` queue
  ([`sm100/instr/acqshminit.md`](../../sm100/instr/acqshminit.md) § Device observations).
- **RTX 5090** — `UMEMSETS` followed by `ACQSHMINIT` in the same warp correctly leaves the
  initialized range zero, but an immediate same-warp `LDS` already observed zero **without**
  `ACQSHMINIT`, so no wait is needed for that ordering in the probed case.
- **No fill-rate or completion-latency measurement exists** on any host; the numbers above time
  the AGU queue and its back-pressure, not the zero-fill itself, and the sm120 note records no
  latency row for the opcode.
