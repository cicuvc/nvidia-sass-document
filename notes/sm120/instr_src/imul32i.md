## Semantics

**Multiply by a 32-bit immediate:** `Rd = Ra × Sb`, with the full 32-bit `Sb` occupying bits [63:32]
([`sm90/instr/imul32i.md`](../../sm90/instr/imul32i.md) § Variants).

- **LO** (`imul32i_lo__RsIR_RIR`, `0x824`) — `Rd = low32(Ra × Sb)`, `IDEST_SIZE` 32.
- **WIDE** (`imul32i_wide__RsIR_RIR`, `0x825`) — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Sb)`, `Pu` = carry, `Rd`
  even-aligned (`MISALIGNED_REG_ERROR`), `IDEST_SIZE` 64.

`fmt` (bit [73]) selects U32/S32 with `S32` as the dump's default.  Both CLASSes are `*(ALT)*` entries of
the IMAD immediate family, so they carry no addend: there is no register-multiplier, UR or constant-bank
shape, no HI mode and no `.X` overlay.  This is the one mnemonic of the multiply group whose sm_120 shape
and opcode pair are **identical** to the sm_90 dump — 2 CLASS, `0x824` / `0x825`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMUL32I` executes on the FMA-Heavy leaf, not the `fmalighter_pipe` the
  dump names: it is listed with `IMAD`/`IMUL` in the leaf-counter scan that adds +128 FMA-Heavy operations
  per 128-instruction stream ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA
  Heavy subpipe of physical Shared FMA Heavy).
- **RTX 5090** — LO forwarding: final value at gap 2 for ALU Lite, FMA Lite and FMA Heavy, 3 fine / 4
  coarse for ALU Heavy.  The malformed-schedule ALU-Heavy observation at gap 2 is `Ra` exactly
  (`0x1fc00000` in that run), not the product ([`../fmaheavy_latency.md`](../fmaheavy_latency.md)
  § Ordinary 32-bit result).
- **RTX 5090** — WIDE halves split: the low 32 bits are visible at 1 for ALU Lite/FMA Lite/FMA Heavy (ALU
  Heavy final at 2, `Ra` at 1), the high 32 bits at 2 and 3 fine / 4 coarse for ALU Heavy
  ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § HI/WIDE GPR outputs).
- **RTX 5090** — the WIDE `Pu` carry reaches an ALU-Lite selector and `P2R` at 3 fine / 4 safe, and an
  effective guard or CBU branch at 7 fine / 12 safe ([`../fmaheavy_latency.md`](../fmaheavy_latency.md)
  § `Pu` predicate output).
- **Not measured**: a sustained (all issue phases) `IMUL32I.WIDE` dependency — the WIDE high half into the
  next wide operation is still an open next step of the issue-to-use study
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步), and no
  arithmetic battery exercises the immediate form's value semantics on silicon.
