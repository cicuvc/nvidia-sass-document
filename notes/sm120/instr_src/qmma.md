## Semantics

**FP8 tensor-core MMA:** `D = A × B + C` at m16n8k16 or m16n8k32, with `srcFmtA` and
`srcFmtB` selecting a format independently per operand.  The sm_120 dump has six CLASSes on
two opcodes: `0x27a` covers dense, the `row_A`/`col_B` alternate and both 2:4-sparse forms
(sparse adds `Re` plus a `sparseId`), while `0x47a` covers the block-scaled `.SF` forms,
which add `Re` (scale-A), `Rh` (scale-B) and the uniform selector `URi` and fix
`scaleVectorSz` to `1X`.  `size` [76:75] is 16816 or 16832; 16816 admits only E5M2/E4M3, and
`.16832` with 8-bit data limits `sparseId`.  `Rd`/`Rc` are 128-bit (four f32) and `Rc` is
alignment-checked.

The format enum is **not** the dump's `SRCFMTA_qmma` 0..5 order: probed on SM120 it is
**E4M3=0, E3M4=1, E2M3=2, E5M2=4, E3M2=5, E2M1=6**, grouped by mantissa width
([`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA.SF; same enum in
[`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `QMMA.16832.F32.E4M3.E4M3` matches nvcc `mma.sync`
  m16n8k32 e4m3: A=B=1.0 with C=10..13 gives 42,43,44,45 (32 k-products), A=2.0 gives
  74,75,76,77, A=0 gives C alone, and the data bits [0:104] equal nvcc's
  (`0x000000020404727a`) ([`test_qmma.py`](../../../tests/asm_construct/test_qmma.py)).
- **RTX 5090** — fp8 inputs carry no special values: the all-ones exponent is ordinary
  (`0x7C` = 384, `0x7E` = 448), only the fully all-ones byte `0x7F`/`0xFF` is NaN
  (canonical `0x7FFFFFFF`), there is no fp8 infinity, and only the FP32 accumulator
  propagates NaN/inf.  The FDA machinery otherwise matches HMMA, the model is bit-exact on
  random signed fragments including exp-15 patterns, and the layout reuses HMMA's 16-bit
  packing — each slot splits into two fp8, byte *i* pairs only with byte *i*, 4 k per pair
  ([`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA (fp8) extension).
- **RTX 5090** — block scaling (`0x47a`, `QMMA.SF…E8`) is real: E8M0 `0x7F`/`0x80`/`0x7E`
  scale A·B by 1×/2×/0.5×, `Re`×`Rh` composes (2×2 → 4×, 2×0.5 → 1×), and `URi`'s low 2
  bits pick which of the four E8M0 bytes of `Re` feeds the block (`sel=0..3` →
  74,75,76,77 / 42,43,44,45 / 42,43,44,45 / C alone for `Re=0x017F7F80`; `URZ` selects
  byte 0); the encoding matches nvcc's `block_scale` lowering
  ([`test_qmma_sf.py`](../../../tests/asm_construct/test_qmma_sf.py)).
- **RTX 5090** — QMMA shares the HMMA tensor subpipe and its 32-clock admission floor
  (`tensor_subpipe_hmma` 16384 for 512 instructions; a mixed HMMA+QMMA pair still reports
  32768), and its cold A/B/C sources cost 1.85 clocks/instruction over all-RZ
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Tensor extension).
- **RTX 5090** — the result is not scoreboarded, like HMMA: the harness pads the
  destination with NOPs before reading `Rd`
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
  subpipes).
- **Not measured**: the F16 destination (`dstfmt`) path, the sparse `sparseId` layout, and
  the row/col alternate's numerical effect; every functional test uses dense F32.
- **RTX 5090 (GB202, sm_120)** — `QMMA.16816.F16.E4M3.E4M3` (`1.0 * 2.0, K=16`, FP16 destination) verified on silicon, producing exact `32.0` per accumulator lane ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
