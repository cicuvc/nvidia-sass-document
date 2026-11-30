## Semantics

**Non-tensor bulk prefetch** — the SASS lowering of PTX `cp.async.bulk.prefetch`: a byte-contiguous, non-tensor
prefetch of a global range into **L2**, the flat-range counterpart of `UBLKCP` just as `UTMAPF` is the
tensor-tile counterpart of `UTMALDG`.  Non-blocking, fire-and-forget: no shared-memory destination, no mbarrier,
no completion to await.  Opcode `0x13bc`, pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue
`VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UBLKPF.L2 [URa], URc [, desc[URe]]`: `URa` the **source** global address (64-bit uniform pair, `Sa`,
2-register aligned), `URc` the size in bytes (32-bit `Ra_URc`; must be a multiple of 16), `desc[URe]` the optional
cache-policy descriptor.  `.L2` has no encoding bit (`L2ONLY`, its only value); `memdesc` [76] selects plain vs
`desc[URe]`, and the PTX `.L2::cache_hint` qualifier is what triggers the descriptor form.  There is no
`dim`/`im2col` and no direction modifier — a prefetch is always global→L2.

`dst_wr_sb` is always 7: the op writes no GPR/UGPR result (`IDEST_SIZE=0`), and the sm_90-side dumps show `rd_sb=0`
as well — unlike `UBLKCP`/`UTMASTG`, which claim rd_sb=1 to protect a real source buffer.  ptxas issues it
unconditionally from all threads (no `ELECT` single-thread gating), unlike the data-moving bulk ops.  The sm_120
dump has four CLASSes on this opcode: `ublkpf__UUU`, `ublkpf__UUU_desc`, and the ALT `ublkpf_one__UUU`/
`ublkpf_one__UUU_desc` adding a `/one` operand; opcode and operand shapes are unchanged from sm_90, and the widths
are `URa` = 64 (`ISRC_A_SIZE=64`), `URc` = 32 (`ISRC_C_SIZE=32`), `URe` = 64 (both `URa`/`URe` carry
`MISALIGNED_REG_ERROR` conditions).

## Measured behaviour

No mnemonic-specific measurement exists for `UBLKPF` on either part: the sm_90 note records cuobjdump/ptxas
vectors only and lists its probe as "not recorded in this note"
([`sm90/instr/ublkpf.md`](../../sm90/instr/ublkpf.md) § Evidence).

- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — two encodings confirmed by `tests/ublkpf_test.cu` and
  `tools/decode_ublkpf.py` (2/2 PASS): plain `UBLKPF.L2 [UR6], UR4` (`Lo64 0x00000000060073bc`, `Hi64
  0x0001e40008000004`) and `UBLKPF.L2 [UR8], UR4, desc[UR6]` (`Lo64 0x00000600080073bc`, `Hi64
  0x0001e40008001004`), where the desc form sets `memdesc` [76] = 1 with `URe` [45:40] = 6.
- **RTX 5090 (GB202, sm_120)** — the closest measured fact is its sibling on the same engine and the same
  `OP_TMA`/`udp_pipe` grouping: plain `UBLKCP.S.G` runs, both single-CTA and in a 2-CTA cluster launch, while the
  `.MULTICAST` bit is rejected with `CUDA_ERROR_ILLEGAL_INSTRUCTION (715)`
  ([`sm90/instr/ublkcp.md`](../../sm90/instr/ublkcp.md) § Issue mode / sm_120 status).  No prefetch was ever
  observed to complete or to be dropped, so the fire-and-forget claim above stays spec-grounded only.
