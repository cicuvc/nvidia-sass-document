## Semantics

**FP64 tensor-core matrix multiply-accumulate:** `D = A × B + C` over IEEE double-precision
elements, i.e. PTX `mma.sync.aligned.m*` for `.f64`.  It is the only tensor instruction on the
`fma64lite_pipe` and carries `VIRTUAL_QUEUE = $VQ_DMMA`
([`sm90/instr/dmma.md`](../../sm90/instr/dmma.md) § Semantics).

- `.size` at [77:76] (`SIZE_DMMA`): 0 = `884` (alias of `8x8x4`), 1 = `16x8x4`, 2 = `16x8x8`,
  3 = `16x8x16`.
- `.rnd` at [79:78] shares the FP64 `Round1` enum: RN (default), RM, RP, RZ.
- Negate and absolute are available on **all three** operands — `Ra` [72]/[73], `Rb`
  [63]/[62], `Rc` [75]/[74]; HMMA offers negate on Ra/Rb only and no absolute value at all,
  and `UPp` [90:87] is the uniform guard predicate.
- `.reuse` is legal on Ra/Rb only for `8x8x4`/`16x8x4`; it is disallowed for `16x8x8` and
  `16x8x16`, where the fragments grow to 512-bit Ra / 256-bit Rb.
- Register groups grow with K: `8x8x4` = 4/4/8 registers (Ra/Rb/Rd), `16x8x16` =
  26 (align 16) / 14 (align 8) / 12 (align 8).
- No sparse or ROW/COL variants exist ([`sm90/instr/dmma.md`](../../sm90/instr/dmma.md) § Modifiers, § Operand register sizes).

The dumped sm_120 encoding is the same single CLASS `0x23f` as the sm_90 dump, but sm_120 types
it `INST_TYPE_DECOUPLED_RD_WR_SCBD` with `IDEST_SIZE = 128`, `ISRC_A/B = 64`, `ISRC_C = 128`
and `MIN_WAIT_NEEDED = 1` (this note's *Properties* table) — a scoreboarded result, unlike the
coupled-emulatable type the sm_90 note gives.

## Measured behaviour

- **No DMMA measurement exists** on either host.  DMMA is deliberately outside the exhaustive
  sm_120 scalar-math leaf scan (which covers `int_pipe`, `fmalighter_pipe`, `fp16_pipe` and
  `fma64lite_pipe` mnemonics but excludes the tensor instructions `HMMA`, `IMMA`, `DMMA`,
  `MXQMMA`, `OMMA`, `QMMA`, `MOVM`)
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and method).
- The pipe-level fact that does apply, on **RTX 5090 (GB202, sm_120)**: the `fp64` NCU counter
  is fed by exactly CLMAD, DADD, DFMA, DMUL and DSETP, and the FP64 redirect/admission model is
  written for `DADD/DMUL/DFMA/DSETP/CLMAD` — DMMA is named in neither, so whether it shares the
  one-per-SM FP64 service or the 7-credit redirect window is untested
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe,
  [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Conclusion).
- **Not measured** on any host: which of the four sizes execute at what occupancy, the reuse
  restriction behaviour, and the `UPp` guard.  The only evidence in the repo is the encoding
  and the emulation/redirect type from the dumps.
- **RTX 5090 (GB202, sm_120)** — `DMMA.884` (`1.0 * 2.0, K=4`) executes on GB202 silicon and produces exact `(8.0, 8.0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
