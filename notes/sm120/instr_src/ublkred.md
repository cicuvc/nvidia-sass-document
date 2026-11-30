## Semantics

**Non-tensor bulk reduction** — SASS's lowering of PTX `cp.reduce.async.bulk`: an element-wise atomic reduction of a
byte-contiguous shared buffer into a destination, the non-tensor sibling of `UTMAREDG`.  Opcode `0x13bb`, pipe
`udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).
Two destination modes: `.G.S` (global ← shared::cta), completed by the bulk-async group (`UTMACMDFLUSH` +
`DEPBAR.LE`), and `.S.S` (shared::cluster ← shared::cta), completed by an mbarrier tx-count with `URc` = mbarrier.

Operands `UBLKRED.<dst>.S.<op>[.<type>] [URb], [URa], URc [, desc[URe]]`: `URb` destination, `URa` the **shared**
source (32-bit, `ISRC_A_SIZE=32`), `URc` the size in 16-byte units on `.G.S`, `desc[URe]` the optional cache-policy
descriptor.  The op is `op` [89:87] — ADD=0, MIN=1, MAX=2, INC=3, DEC=4, AND=5, OR=6, XOR=7 — and the element type is
`sz` [84:81] — U32=0 (default, unprinted), S32=1, U64=2, S64=3, F16.RN=4, F32.RN=5, F32.FTZ.RN=6, F64.RN=7, BF16.RN=8
(9–15 INVALID) — carried explicitly because, unlike `UTMAREDG`, there is no tensor map to hold it.  Legality mirrors the
PTX redOp×type matrix: `.dst==S` limits the type to U32/S32/U64; `S`+`U64` forces ADD; S32/U64 forbid INC/DEC; S64
allows only MIN/MAX; F16.RN/BF16.RN allow only ADD/MIN/MAX; F32.RN/F32.FTZ.RN/F64.RN allow only ADD.

`rd_sb=1` on `.G.S` protects the shared source (WAR) until the engine reads it, drained by `wait_group.read`
(`DEPBAR.LE`); `.S.S` runs `rd_sb=0` with tx-count completion plus single-thread `ELECT` framing, like a load;
`dst_wr_sb` is always 7.  The sm_120 dump has four CLASSes on this opcode (`ublkred_`, `ublkred_desc_`, plus ALT
`ublkred_one_`/`ublkred_desc_one_` adding `/one`), splits `sem`/`sco` into `SEM_ublkcp` + `SCO`, routes `mem` [80:77]
through `TABLES_mem_6`, and moves the operand fields to `Rb` [39:32], `Ra` [31:24] and `Ra_URc` [71:64].

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 13.0 / driver 580.65, block=1)** — all eight U32 redOps verified element-wise with a
  hand-written `UBLKRED.G.S.<OP> [UR8], [UR10], UR11` (shared fill via STS at 0x800, pre-initialized global
  destination, `UTMACMDFLUSH` + `DEPBAR.LE SB0,0` completion), giving `dst[i] = dst[i] <redOp> src[i]`: `ADD`
  `0x20+0x10→0x30`, `MIN`/`MAX` standard, `0x20&0x30=0x20`, `0x20|0x30=0x30`, `0x20^0x30=0x10` for AND/OR/XOR ([`test_ublkred.py`](../../../tests/asm_construct/test_ublkred.py)).
- **RTX 5090** — **INC** takes the source element as cap, classic atomic-inc `dst = (dst < src) ? dst + 1 : 0` (both
  `dst==src` and `dst>src` give 0); **DEC** mirrors it: `dst = (dst == 0 || dst > src) ? src : dst - 1` — both match
  PTX's "result in the range [0..x] where x is the source value".
- **RTX 5090** — the size operand is in **16-byte units, not bytes**: `URc=1` reduces 16 bytes (4 U32), `URc=2`
  reduces 32 bytes (8 U32) ([`sm90/instr/ublkred.md`](../../sm90/instr/ublkred.md) § S2G semantics).
- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — 17 encodings confirmed by `tests/ublkred_test.cu` and
  [`decode_ublkred.py`](../../../tools/decode_ublkred.py) (17/17 PASS), covering every redOp and type suffix plus one
  `.S.S` form.  ptxas's own sm_120 lowering brackets the op as `@P0 ELECT P1` →
  `UBLKRED.G.S.ADD [UR8], [UR5], UR4 &rd=0x2` → a retry handshake → `UTMACMDFLUSH &rd=0x0` →
  `DEPBAR.LE SB0, 0x0`; the hand-built form skips the handshake and works identically.
- **Not measured on the sm_120 part**: `F32.FTZ.RN` (sz=6 — no PTX qualifier was found that emits it) and the `.S.S`
  cluster-reduce completion detail.
