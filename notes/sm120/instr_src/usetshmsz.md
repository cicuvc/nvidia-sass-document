## Semantics

**Per-warp shared-memory bound and its commit:** `USETSHMSZ size` shrinks the issuing hardware
warp's shared-address bound to the immediate **total window top** `T` (the reserved 1 KiB prefix
included, so not a user-byte count), and `USETSHMSZ.FLUSH` submits the warp's current value to the
CTA allocator so the scheduler can backfill the released SRAM; a size may only decrease
([`sm90/instr/usetshmsz.md`](../../sm90/instr/usetshmsz.md) § `.FLUSH` and dynamic occupancy).

3 CLASS in the sm120 dump: `usetshmsz__Ib` (`0x19c9`, `UImm(20)` size `Sb`), `usetshmsz__URb`
(`0x13c9`, uniform-register size) and `usetshmsz__FLUSH` (no operand, bit [72]); `IDEST_SIZE` is
0, `ISRC_B_SIZE` 20/32, type `INST_TYPE_DECOUPLED_RD_SCBD` with `$VQ_USETSHMSZ`, so with no result
register only `req_bit_set`/`src_rel_sb` order it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — strict monotone decrease: on a 4 KiB window `0x1000` is legal
  while `0x2000`/`0x8000` trap CUDA 715; after `0x200`, `0x400` is illegal though below the
  original `0x1000` while `0x100` stays legal, and `0x800 → 0x400 → 0x200 → 0x100 → 0x80 → 0x0`
  all execute.  Values must be multiples of 128 B — `0x0`, `0x80`, `0x100`, `0x180`, `0x1000`
  pass, `0x40`, `0x7F`, `0x101`, `0x1C0` trap 715 — and the UR form obeys the same rules.
- **RTX 5090** — the state is per hardware warp: shrinking warp 0 does not stop warp 1 using a
  high shared address, yet lanes 16--31 observe the smaller bound after only lanes 0--15 executed
  it.  A fresh bound is `0x400 + align_up(S,0x80)`, so `#pragma SHARED(0x1000)` makes `0x1400`
  legal and `0x1480` trap; after `0x200`, `@0x80` `STS/LDS` works while `@0x400` faults 700.
- **RTX 5090 (170-SM part)** — `.FLUSH` really returns SRAM: 5000 CTAs of block 32 over a 64 KiB
  declaration peak at 170 CTAs (1 CTA/SM) untouched, shrink-only or FLUSH-only, but shrink + FLUSH
  reaches 1360 CTAs (8 CTA/SM); block 64, 64 KiB→32 KiB + FLUSH, reaches 2 CTA/SM against 3 static.
- **RTX 5090** — after FLUSH the charge is exactly `T` with no second prefix, and
  `0x400 + align_up(S,0x80)` with the 102400-byte pool and 128-byte quantum reproduces backfill
  ([`../arch/shared_memory_allocator.md`](../arch/shared_memory_allocator.md) § Result); no growth
  protocol ever worked — `BAR.SYNC`, `.FLUSH`, `ACQSHMINIT`, unused-bit 73--90 sweeps and
  USETMAXREG-shaped `TRY_ALLOC` patterns all still trapped, and mixed FLUSH values faulted 719.
