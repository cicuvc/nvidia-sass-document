## Semantics

**Non-tensor bulk copy** — the SASS lowering of PTX `cp.async.bulk`: a byte-contiguous copy run by the TMA engine
between global and shared memory (`UTMALDG`/`UTMASTG` are the tensor-tile counterparts).  Opcode `0x13ba`, pipe
`udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UBLKCP.<dst>.<src>[.mods] [URb], [URa], URc [, desc[URe]]`: `URb` destination address (64-bit pair),
`URa` source (`Sa`; 64-bit global pair when `src==G`, else 32-bit shared), `URc` the **copy size in 16-byte units**,
`desc[URe]` the optional memory descriptor.  Direction bits `dst` [73] / `src` [74] (`G`=0, `S`=1) are constrained —
`S.G` load, `G.S` store, `S.G.MULTICAST` cluster multicast, `S`/`S` rejected — alongside `multicast` [75], `memdesc`
[76], `mem` [80:77] (`sem`/`sco`), `sp2` [82:81] and `seq` [83].

Completion is out-of-band: mbarrier tx-count (load) or the bulk-async group `UTMACMDFLUSH` + `DEPBAR.LE` (store), so
`dst_wr_sb` is always 7 (`IDEST_SIZE=0`, no GPR result) while `rd_sb` protects the source uniform registers until the
engine has read them.  The sm_120 dump has four CLASSes on this one opcode — `ublkcp_`, `ublkcp_desc_`, plus the ALT
`ublkcp_one_`/`ublkcp_desc_one_` adding a `/one` operand — and, against sm_90, adds a `BYTE_MASK` bit [84]
(`.DST_G_BYTE_MASK` requires global destination + shared source) and routes `mem` [80:77] through `TABLES_mem_6`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `URc` is the **size, not an mbarrier**: `URc=1` copies 16 bytes, `URc=2` copies 32,
  `URc=0x10` copies 256 (size = `URc × 16`); the load-direction mbarrier is implicit, armed by the preceding
  `SYNCS.ARRIVE.TRANS64` expect_tx ([`sm90/instr/ublkcp.md`](../../sm90/instr/ublkcp.md) § Semantics, "Correction (sm_120, CUDA 13.0)").
- **RTX 5090** — the completion mbarrier rides in the **high word of the `URb` pair** (`URb` = shared destination,
  `URb+1` = mbarrier); a "clean" `{dest, 0}` pair copies the data but completes an uninitialized mbarrier at shared
  offset 0, seen as a hang or 715 in cluster mode.  Multicast would pack the CTA mask in `URc` high bits,
  `URc = (ctaMask << 16) | (bytes/16)` — `mask 0x3` with 512 bytes gives `URc = 0x30020`.
- **RTX 5090** — warp-collective, not elected-thread: whole warp and `@!P1` (31 threads) both land the copy and
  complete the mbarrier, while `@P1` (elected thread only) **hangs** with no completion.
- **RTX 5090** — `.MULTICAST` does **not** work on this part: `UBLKCP.S.G.MULTICAST` faults
  `CUDA_ERROR_ILLEGAL_INSTRUCTION (715)` in every issue mode (whole-warp / elected-only / non-elected), while plain
  `UBLKCP.S.G` works single-CTA and in a 2-CTA cluster launch
  ([`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)); ptxas emits no sm_120 `.multicast::cluster` lowering.
- **RTX 5090 (CUDA 13.0 / driver 580.65, block 32 and block 1)** — the hand-built 512 B `UBLKCP.S.G` + `try_wait`
  flow of [`test_ublkcp.py`](../../../tests/asm_construct/test_ublkcp.py) isolated three requirements: 8 NOPs between
  `ELECT P0` and the `@!P0 BRA` (a stale `P0=false` otherwise makes the elected thread skip the copy); never reuse
  `UR4/UR5` (the `SLOT_DEFAULT_CDESC` pair) for the mbarrier-init computation (init-garbage descriptors give a flaky
  `CUDA_ERROR_LAUNCH_FAILED` 719); and the `SYNCS.PHASECHK.TRANS64.TRYWAIT` spin must branch back on the PHASECHK's
  **own** predicate — a derived-predicate back-edge never completes the phase, even after `0x2000000` iterations.
