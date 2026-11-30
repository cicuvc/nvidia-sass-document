## Semantics

**Integer tensor-core MMA:** `D = A × B + C`, warp-collective like HMMA, with `M = 8`
(dense) or 16 (sparse), `N = 8`, `K ∈ {16, 32, 64}`; A/B are integer u8/s8 (the enum carries
only `U8 = 0`, `S8 = 1`, independently for A and B) and C/D accumulate in s32.  The dump's
two CLASSes share one opcode `0x237`: sparsity is signalled by the `sp` slot wired to bit
[72], not by a separate opcode, and there are no indexed-RF variants
([`sm90/instr/imma.md`](../../sm90/instr/imma.md) § Variant overview).

Size is a non-contiguous 3-bit field at [86:85,75]: dense `8816 = 0`, `16816 = 4`,
`16832 = 5`; sparse `8832 = 2`, `16832 = 5`, `16864 = 6`.  `sat` [82] selects the saturating
form.  The layout qualifiers are single-value encodings — `ROW` (`row_A`, [73] = 0) on `Ra`
and `COL` (`col_B`, [74] = 1) on `Rb` — so the assembler rejects an `IMMA` that omits them
([`test_imma_syntax.py`](../../../tests/asm_construct/test_imma_syntax.py)).  As on HMMA,
`opex` is wired to `reuse_src_b` only ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)
§ Tensor admission and subpipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IMMA.16816.U8.U8` runs on a tensor subpipe distinct from
  HMMA/QMMA: it increments `tensor_subpipe_imma` and occupies 16 active cycles per
  instruction versus 32 for HMMA/QMMA in these forms (8192 tensor-active cycles for one
  warp × 512 instructions, 16384 for a two-warp pair)
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — a same-subcore IMMA pair costs 22903 math-stalled warp events against
  22484 for the `@P6` predicated-off contender, while `tensor_subpipe_imma` stays exactly
  16384 in every case: the tensor pipe is reserved before effective predication
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — the HMMA/QMMA and IMMA subpipes partially overlap (24576 summed subpipe
  cycles against about 19528 overall tensor activity for the mixed pair) yet a same-subcore
  mixed pair adds about 9300 math-throttle events, i.e. a common tensor admission level
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission).
- **RTX 5090** — cold A/B/C sources cost 1.77 clocks/instruction over the all-RZ form,
  identical on the full-rate RTX PRO 6000 (1.77), i.e. less RF row demand than HMMA/QMMA
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission).
- **RTX 5090** — burst admission is `T(0)=5`, `T(1)=6`, `T(2)=22` and then exactly 16
  clocks/instruction, so one warp sees a single active IMMA leaf credit
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Queue and credit levels).
- **RTX 5090** — result retirement joins the parity-bank commit service at phases 3/7/11
  (HMMA/QMMA: 2/6/10), one clock later with a GPR destination than with RZ, and it is not
  covered by the general scoreboards (§ Tensor operand and result connection to the RF of
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **Not measured**: no bit-exact functional check of IMMA's arithmetic is recorded — the
  only IMMA-specific test is the `.ROW`/`.COL` encoding regression above, and the pipe
  probes use predicated-off or unconsumed destinations.
- **RTX 5090 (GB202, sm_120)** — minimal warp-wide functional check verified: `IMMA.16816.S8.S8` (`1s * 2s, K=16`) produces exact `(32, 32, 32, 32)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
