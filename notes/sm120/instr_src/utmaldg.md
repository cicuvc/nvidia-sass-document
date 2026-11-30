## Semantics

**Tensor load** — the SASS lowering of PTX `cp.async.bulk.tensor…` in the load direction (global → shared::cluster): one
elected thread launches an asynchronous 1D–5D tensor-tile copy driven by a 128-byte tensor-map descriptor, and the copy
engine decrements an mbarrier's transaction (byte) count as data lands (`complete_tx::bytes`).  Opcode `0x15b4` (plain
`.tile`, no `URc`) / `0x13b4` (with a printed `URc`, i.e. im2col and/or multicast), pipe `udp_pipe`,
`INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UTMALDG.<dim>[.mods] [URb], [URa] [, URc] [, desc[URe]]`: `URb` is the shared destination **plus the mbarrier
address plus the coordinate block** (`Ra_URb`, sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`,
2-register aligned), `URc` the mbarrier address (tx-count) or the cluster CTA mask for multicast (0x13b4 only),
`desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 = dst smem, URb+1 = mbarrier address, URb+2 =
coord[1] (dim1), URb+3 = coord[0] (dim0)}** — the mbarrier rides *inside* the coordinate block and the order is reversed
against the PTX `{c0, c1}` operand.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4), `im2col` (`fc` [82], 3D/4D/5D only), `multicast`
(`sz` [75], 0x13b4 only), `memdesc` [76]; `ISRC_B_SIZE = 96 + {2D:+32…5D:+128}`.  `rd_sb=1` protects the
descriptor/coordinate uniform registers from a later writer until the engine consumes them, `dst_wr_sb` is always 7
because completion is the mbarrier tx-count rather than a write scoreboard, and `stall=12` with `bit4=0` (yield) means
the elected thread fires the copy and does not wait.  The sm_120 dump has eight CLASSes (0x15b4 and 0x13b4, each with
`_desc` and ALT `_one_` siblings), adds a `/ONLY1CTA("1CTA"):cluster_sz` operand, and its `mode` enum admits `.W`/`.W128`
beside `.IM2COL` — so the `URc` form requires at least one of im2col/W/W128/multicast.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the hand-built `UTMALDG.2D` flow of
  [`test_utmaldg.py`](../../../tests/asm_construct/test_utmaldg.py) reproduces the load end-to-end (global-map
  descriptor, `ELECT P0` + 8 NOPs + `@!P0 BRA`, expect_tx, `PHASECHK` spin); leaving the mbar slot 0 makes completion
  target barrier@0 and the phase never completes, and `?WAIT12_END_GROUP` usched is **required** (`?WAIT5` faults 719
  with an otherwise identical encoding) while the ptxas retry handshake is not.  Coords `{0,0}` and `{0,8}` confirm
  `URb+2` = dim1 offset, `URb+3` = dim0 offset ([`sm90/instr/utmaldg.md`](../../sm90/instr/utmaldg.md) § Hand-built SASS reproduction).
- **RTX 5090** — `[URa]` is a **direct 64-bit GPU pointer** to the 128-byte descriptor, accepted in any address space:
  `LDCU.64 UR4, c[0x0][0x348]` (grid-constant) and `c[0x0][0x380]` (plain global pointer) give identical SASS, and a
  readback confirmed descriptor bytes 0-7 = the host `CUtensorMap` `d_src` pointer ([`../encoding-addressing.md`](../encoding-addressing.md) § UTMALDG / TMA: direct GPU pointer).
- **H800 (sm_90 silicon)** — descriptor-hit issue is a fixed **12 cycles/request**; a same-address descriptor-cache hit
  measures **319** cycles against **577** for a fresh address (≈258 saved), and `UTMACCTL.IV` then reuse measures **539**
  ([`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) § Descriptor-cache hit/miss).
- **Not measured on the sm_120 part**: the 3D–5D coordinate-block packing — only the 2D layout was exercised.
