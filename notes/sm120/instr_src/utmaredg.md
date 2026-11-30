## Semantics

**Tensor reduction store** — the SASS lowering of PTX `cp.reduce.async.bulk.tensor`: a TMA tensor store (shared::cta →
global) that **atomically reduces** the tile into the destination tensor instead of overwriting it.  Framing is identical
to `UTMASTG` — one elected thread, bulk-async-group completion (`UTMACMDFLUSH` + `DEPBAR.LE`) — plus a `RedOp` modifier.
Opcode `0x13b6`, pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only
(`SHADER_TYPE==CS`).

Operands `UTMAREDG.<dim>[.IM2COL].<op> [URb], [URa] [, desc[URe]]`: `URb` is the shared source plus the tile
**coordinate** block (`Ra_URb`, multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`,
2-register aligned), `desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 = shared source, URb+1 =
coord[1] (dim1), URb+2 = coord[0] (dim0)}** — the same layout as `UTMASTG` and reversed against PTX `{c0, c1}`.  There is
no mbarrier/`URc` and no multicast: a reduction store completes through the bulk group, so it has no consumer barrier.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4, 5–7 INVALID), `im2col` (`fc` [82], 3D/4D/5D only),
**`op` (`Pnz` [89:87], RedOp ADD=0, MIN=1, MAX=2, INC=3, DEC=4, AND=5, OR=6, XOR=7)** and `memdesc` [76].  `op` in the
`Pnz` slot is the only structural difference from `UTMASTG` (in arithmetic ops `Pnz` is a predicate-nonzero output), and
`ISRC_B_SIZE = 64 + {2D:+32…5D:+128}` matches UTMASTG's coordinate payload.  `rd_sb=1` on every case protects the shared
source until the engine has read it, drained by `cp.async.bulk.wait_group.read`; `dst_wr_sb` is always 7.  The sm_120 dump
has four CLASSes on the unchanged opcode (`utmaredg_`, `utmaredg_desc_`, plus ALT `_one_` siblings) with a `mode` operand
`MODE_utmaredg` (TILED/IM2COL) and the `.IM2COL only with .3D, .4D and .5D` condition; no element-type field exists —
that stays in the tensor map.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — [`test_utmaredg.py`](../../../tests/asm_construct/test_utmaredg.py) reproduces
  `UTMAREDG.2D` for all eight RedOps with a UINT32 tensor map and a simple `ELECT P0` + 8 NOPs + `@!P0 BRA` guard: fill
  the shared tile → single `UTMAREDG.2D.<OP> [UR8], [UR16]` → `UTMACMDFLUSH` → `DEPBAR.LE SB0, 0x0` (bulk_group
  completion, **no mbarrier**).  No retry handshake and no special usched are required (plain `?trans1` works, unlike
  `UTMALDG`).
- **RTX 5090** — element-wise semantics verified as `dst[i] = dst[i] <op> src[i]`, with INC/DEC matching the classic
  atomic caps (the same ones `UBLKRED` measured): `INC: (dst < src) ? dst+1 : 0`, `DEC: (dst==0 || dst>src) ? src :
  dst-1` ([`sm90/instr/utmaredg.md`](../../sm90/instr/utmaredg.md) § Hand-built SASS reproduction).
- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — 11 encodings confirmed by `tests/utmaredg_test.cu` and
  [`decode_utmaredg.py`](../../../tools/decode_utmaredg.py) (11/11 PASS); each RedOp step of +1 shifts Hi64 by
  `0x00800000` (`ADD ...08008000` → `MIN ...08808000` → … → `XOR ...0b808000`), and `dim` is Hi64 [81:79].
- **Not measured on the sm_120 part**: the reduction element type/precision (f16/bf16/f32/s32/u32 is likely carried in
  the tensor-map descriptor — no type field was observed) and whether the `_desc` form is emitted from stock PTX.
