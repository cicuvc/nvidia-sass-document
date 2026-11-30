## Semantics

**Tensor store** — the SASS lowering of PTX `cp.async.bulk.tensor…` in the store direction (shared::cta →
global): one elected thread launches an asynchronous 1D–5D tensor-tile copy from shared to global driven by
a 128-byte tensor-map descriptor.  Unlike the load there is **no mbarrier, no `URc` operand and no
multicast**: stores complete through the **bulk-async group** (`UTMACMDFLUSH` + `DEPBAR.LE`).  Opcode
`0x13b5` — a single opcode, with no 0x15b4/0x13b4-style split
([`sm90/instr/utmastg.md`](../../sm90/instr/utmastg.md) § Variant overview) — pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`,
virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UTMASTG.<dim>[.IM2COL] [URb], [URa] [, desc[URe]]`: `URb` is the shared source plus the tile
**coordinate** block (`Ra_URb`, multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer
(`Sa`, 2-register aligned), `desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 =
shared source, URb+1 = coord[1] (dim1), URb+2 = coord[0] (dim0)}** — reversed against the PTX `{c0, c1}`
operand, with no mbarrier slot because stores have no consumer barrier.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4, 5–7 INVALID), `im2col` (`fc` [82], 3D/4D/5D
only), `memdesc` [76]; there is no `sz`[75] or `Ra_URc`[69:64] field.  `ISRC_B_SIZE = 64 + {2D:+32…5D:+128}` —
base **64**, against UTMALDG's 96, because the load also carries the shared-destination register in `URb`.
`rd_sb=1` on every store protects the **shared source** from a later writer (WAR) until the engine has read
it — exactly what `cp.async.bulk.wait_group.read` waits on; `dst_wr_sb` is always 7.  The sm_120 dump has
four CLASSes on the unchanged opcode (`utmastg_`, `utmastg_desc_`, plus ALT `_one_` siblings) and adds a
`mode` enum `MODE_utmastg` with **`.SCATTER4`** (`only with .2D tensors`) alongside `.TILED`/`.IM2COL`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — [`test_utmastg.py`](../../../tests/asm_construct/test_utmastg.py) reproduces
  `UTMASTG.2D` end-to-end: fill the shared tile → single `UTMASTG.2D [UR8], [UR16]` → `UTMACMDFLUSH` →
  `DEPBAR.LE SB0, 0x0` (bulk_group completion, **no mbarrier**).  No retry handshake and no special usched
  are needed (plain `?trans1` works — contrast `UTMALDG`, which needs `?WAIT12_END_GROUP`); coords `{0,0}`
  and `{0,8}` confirm `URb+1` = dim1 offset and `URb+2` = dim0 offset.
- **RTX 5090** — descriptor-hit `UTMASTG` initially issues at nearly one instruction per cycle, then the
  steady interval is exactly `tile bytes / 32 B/cycle`: 256→8, 1,024→32, 2,048→64, 4,096→128 and 8,192→256
  cycles.  At 64 commands the end-to-end time is ≈`50 + total_bytes/32` cycles for every tile size, with
  tails of 89, 257, 481, 929 and 1825 cycles ([`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md)
  § Tensor-mode S2G).
- **RTX 5090** — a same-GPU `UBLKCP.G.S` control is nearly bit-for-bit identical after descriptor prefetch:
  4-KiB totals run 178/306/562/1074/1586/2098/4146/8242 cycles for 1/2/4/8/12/16/32/64 commands against
  180/308/564/1076/1588/2100/4148/8244 for `UBLKCP.G.S`, both with a 929-cycle saturated tail and a
  128-cycle steady 4-KiB issue interval.
- **Not measured on the sm_120 part**: whether the `_desc` (memdesc=1) store form is emitted from stock PTX.
