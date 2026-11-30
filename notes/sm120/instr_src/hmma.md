## Semantics

**Half-precision tensor-core MMA:** `D = A × B + C` over a 16×8 tile, `K` from {4, 8, 16,
32} by variant and sparsity; the warp is the collective and each of the 32 lanes holds a
fragment of A (`Ra`), B (`Rb`) and the accumulator (`Rc` in, `Rd` out).  `srcfmt` is F16 /
BF16 / TF32 / E6M9 and `dstfmt` the F16 (2-register) or F32 (4-register) accumulator;
BF16/TF32/E6M9 need `dstfmt = F32`, `.1684` is TF32-only and TF32 cannot use `.16816`
([`sm90/instr/hmma.md`](../../sm90/instr/hmma.md) § Modifiers).

The sm_120 dump keeps four CLASSes on two opcodes: dense and 2:4-sparse (sparse adds `Re`
and a 2-bit `id`) crossed with register-file (`0x23c`) and indexed-RF (`0x1e79` →
`R[URd]`, `R[URc]`, `URd == URc` required).  `Ra`/`Rb` take the negate modifier and
`opex` is wired to `reuse_src_b` alone — `Rb.reuse` is the only reuse bit left
([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
subpipes).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — bit-exact against nvcc `mma.sync`: one m16n8k16 fragment
  with A=B=1.0 and C=10..13 gives 18,19,20,21 in `BF16` but 26,27,28,29 in `F16` — A·B is 8
  (bf16) vs 16 (f16) for the same fragment pattern — and a hand-assembled
  `HMMA.16816.F32.BF16` matches nvcc on data bits [0:104]
  ([`sm90/instr/hmma.md`](../../sm90/instr/hmma.md) § Verified encodings, run as
  [`test_hmma.py`](../../../tests/asm_construct/test_hmma.py)).
- **RTX 5090** — accumulation is the Fused-Dot-Add model: the align step keeps F=25
  fractional bits and the FP32 output truncates (RZ, not RNE) at the 23rd fractional bit,
  so `1.0 + 3·2⁻²⁴` gives `0x3f800001` and `−1.0 + 3·2⁻²⁴` gives `0xbf7ffffe`; NaN gives
  the canonical `0x7fffffff`, `0 × ∞` is NaN, and subnormal f16 inputs are honoured
  (§ Bit-level precision of that note; model in
  [`hmma_model.py`](../../../tools/hmma_model.py)).
- **RTX 5090** — the accumulator result is not scoreboarded: 8 NOP after the HMMA faults
  `0x715` (`CUDA_ERROR_ILLEGAL_INSTRUCTION`) and 16 NOP is reliable (§ Latency of that
  note; assembler rule in [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **RTX 5090** — admission floor is exactly 32 clocks/instruction for
  `HMMA.16816.F32.BF16` (RTX PRO 6000: exactly 16), `T(0)=5`, `T(1)=6`, then about 32 per
  instruction; cold A/B/C sources add about 1.97 clocks/instruction over all-RZ (4.43 on
  the full-rate PRO 6000), and a predicated-off contender keeps its full subpipe-active
  count (§ Queue and credit levels, § Tensor admission and subpipes of that note).
- **RTX 5090** — indexed accumulator: `R[UR4]` with UR4=40 updates {R40,R41,R42,R43} and
  returns the same 26,27,28,29 as the fixed-register form, at identical timing
  (2022/4070/8166/16358 clocks at 64/128/256/512 instructions)
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § No additional visible execution
  resource).
- **Not measured**: the sparse `Re` metadata layout, the indexed-RF descriptor, TF32/E6M9
  numerics, and any `depbar` form of the result wait.
- **RTX 5090 (GB202, sm_120)** — `HMMA.1688.F32.TF32` (`1.0 * 2.0, K=8`) verified on silicon, producing exact `(16.0, 16.0, 16.0, 16.0)` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
