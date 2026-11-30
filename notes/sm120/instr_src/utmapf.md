## Semantics

**Tensor prefetch** — the SASS lowering of PTX `cp.async.bulk.prefetch.tensor`: a non-blocking prefetch of a tensor tile
from global memory into **L2** through the same 128-byte tensor-map descriptor mechanism as `UTMALDG`, but with no
shared-memory destination and no mbarrier — it only warms the cache.  Opcode `0x15b8` (plain `.tile`) / `0x13b8` (with a
printed `URc`, i.e. `.IM2COL`), pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35),
compute-only (`SHADER_TYPE==CS`).

Operands `UTMAPF.L2.<dim>[.IM2COL] [URb], [URa] [, URc] [, desc[URe]]`: `URb` is the tile **coordinate** block (`Ra_URb`,
multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`, 2-register aligned), `URc` the extra
im2col-offset operand (0x13b8 form only), `desc[URe]` the optional memory descriptor.  `.L2` is mandatory in print with
**no encoding field** (`L2ONLY` has a single value); `dim` is `rndMode` [81:79] (TENSORDIM 1D=0…5D=4), `im2col` is `fc`
[82] (`IM2COLONLY`, 3D/4D/5D only — that is what switches the opcode to 0x13b8), `memdesc` [76].  There is no `sz`[75]
multicast field: a prefetch never multicasts.

The coordinate payload is `ISRC_B_SIZE = 32 + {2D:+32…5D:+128}` — base **32**, smaller than `UTMALDG`'s 96 and
`UTMASTG`'s 64, because a prefetch needs no shared-destination register, only coordinates.  `dst_wr_sb` is always 7
(`IDEST_SIZE=0`) and the observed `rd_sb=0` claims no read scoreboard either: there is no shared source to protect and
no completion to await.  ptxas emits it unconditionally from all threads — no `ELECT` gating, unlike the data-moving TMA
ops.  The sm_120 dump carries eight CLASSes (`utmapf_URc__UUU` 0x13b8 and `utmapf__UUU` 0x15b8, each with a `_desc` and
an ALT `_one_` sibling); the plain forms force `mode == TILED`, the `URc` forms also accept `.GATHER4`, and `.GATHER4 can
only be used with .2D tensors`.

## Measured behaviour

No mnemonic-specific measurement exists for `UTMAPF` on either part: the sm_90 note records cuobjdump/ptxas vectors only
and lists its probe as "not recorded in this note" ([`sm90/instr/utmapf.md`](../../sm90/instr/utmapf.md) § Evidence).

- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — six encodings confirmed by `tests/utmapf_test.cu` and
  [`decode_utmapf.py`](../../../tools/decode_utmapf.py) (6/6 PASS); `dim` is Hi64 [81:79], `.IM2COL` sets [82]
  (3D+IM2COL Hi64 = `0x...050004`) and the opcode switches to 0x13b8.
- **RTX 5090 (GB202, sm_120)** — the closest measured fact is the descriptor path it shares: the hand-built `UTMALDG.2D`
  reproduction runs end-to-end on this part, so a global-memory 128-byte tensor map plus a reversed coordinate block is a
  working input to the TMA engine ([`sm90/instr/utmaldg.md`](../../sm90/instr/utmaldg.md) § Hand-built SASS reproduction);
  its probe line is the RTX 5090 run recorded in [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md).  The
  prefetch itself was never issued on silicon, so "fire-and-forget into L2" and the `rd_sb=0` no-completion reading stay
  spec-grounded only.
- **Not measured on the sm_120 part**: `.L2::cache_hint` (whether the policy adds a field or another operand) and the additional load modes — only `.tile` and `.im2col` were ever assembled.
