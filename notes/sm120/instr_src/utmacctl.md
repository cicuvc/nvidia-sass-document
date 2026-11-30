## Semantics

**TMA descriptor cache control** — manages the coherence of the cached `CUtensorMap` copies in the TMA descriptor
cache, and moves no tile data.  It is the SASS lowering of PTX `fence.proxy.tensormap` on the *acquire* side (→ `.IV`)
and of `prefetch.tensormap` (→ `.PF`); the *release* side becomes a plain `MEMBAR.ALL.GPU` + `ERRBAR`/`CGAERRBAR`
sequence, not a UTMACCTL.  Pipe `udp_pipe`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Two encodings:
- **`0x19b9` (`utmacctl_URa_`)** — a 64-bit uniform-register descriptor address `[URa]` (`ISRC_A_SIZE=64`),
  `INST_TYPE_DECOUPLED_RD_SCBD`, with a `cop` modifier in `fc` [82]: **`.IV`** = 0 (invalidate the cached descriptor
  at `[URa]`), **`.PF`** = 1 (prefetch it into the TMA cache).
- **`0x9b9` (`utmacctl_`)** — operandless, `ivall` in `clear` [83] = `IVALL`; invalidates all cached descriptors.  Its
  `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` ties it into the DEPBAR/branch-unit dependency machinery.  Both opcodes are
  among the shortest in the TMA family (12-bit values, bit [91]=0).

On the sm_120 part the coherent model is **two-level**: `UTMACCTL.IV` invalidates only the SM-local TMA cache, so ptxas
pairs it with the Blackwell-only `CCTL.E.C.LDCU.IV.DEEP [URa]` (L2-side LDCU invalidate) after a
`DEPBAR {5,4,3,2,1,0}`; sm_90 has no CCTL-LDCU form and emits `DEPBAR` + `UTMACCTL.IV` alone.  The sm_120 dump keeps the
same four CLASSes (`utmacctl_`, `utmacctl_URa_`, plus ALT `_one_` siblings) with unchanged opcodes.

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 12.8 / driver 580, 32 threads)** — a two-phase hand-assembled experiment
  (`UTMALDG.2D` from descriptor **A**, the elected thread rewrites descriptor words 0/1 to **B**, `UTMALDG.2D` again
  from the *same* address) gives the decisive matrix: nothing / membars+`DEPBAR.ALL` / `CCTL.E.C.LDCU.IV.DEEP` alone /
  `UTMACCTL.IV` alone / `UTMACCTL.PF` alone / `UTMACCTL.IVALL` alone all read back **A (stale)**, while
  `CCTL.E.C.LDCU.IV.DEEP` + `UTMACCTL.IV` and the same CCTL + `UTMACCTL.IVALL` both read **B**.  So **both**
  invalidations are required, `.PF` prefetches but never makes a rewritten descriptor visible, and `CCTL …SHALLOW` +
  `UTMACCTL.IV` stays stale ([`sm90/instr/utmacctl.md`](../../sm90/instr/utmacctl.md) § Empirical verification).
- **RTX 5090** — the pair works in either order and even **before** the descriptor write; the membar/ERRBAR/CGAERRBAR/
  DEPBAR prefix is not needed for the cache-refresh effect.  The PTX cross-check agrees: `release`+`acquire` and
  `acquire` alone both refresh, `release` alone and no fences stay stale.  The acquire `.cta/.cluster/.gpu/.sys` scope
  does **not** change the emitted SASS, and the driver already flushes the descriptor cache at kernel boundaries.
- **RTX 5090** — encodings confirmed: `UTMACCTL.IV [UR4]` (`Lo64 0x00000000040079b9`, `Hi64 0x0003e20008000000`) and
  `UTMACCTL.PF [UR4]` (`Hi64 0x0001e40008040000`), with the sm_120 acquire also emitting `CCTL.E.C.LDCU.IV.DEEP [UR4]`
  (`Hi64 0x001e240009c08000`); `decode_utmacctl.py` is 2/2 empirical PASS plus one spec-derived `UTMACCTL.IVALL`
  (0x9b9), which stock PTX never emitted here.
- **Not measured on the sm_120 part**: what triggers the operandless `.IVALL` from user PTX.
