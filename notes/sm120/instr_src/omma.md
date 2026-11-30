## Semantics

**MXFP4 block-scaled tensor-core MMA:** `D = A × B + C` at m16n8k64 with 4-bit (e2m1)
elements, where each product is scaled by a per-32-column E8M0 factor:
`d = Σ_k (a·2^(eA−127))·(b·2^(eB−127)) + c`.  The sm_120 dump gives `OMMA` two CLASSes on
opcode `0x47f` — `omma_scale_` (dense) and `omma_sp_scale_` (adds `spformat` and
`sparseId`) — with operands `Rd, Ra, Rb, Rc, Re, Rh, URi`: `Re` is scale-A, `Rh` scale-B
and `URi` the uniform selector register.  `scaleVectorSz` is pinned to `2X`, and the
legal-encoding table rejects anything but E2M1 source formats with an E8 scale format
(`.2X only allows E2M1 srcfmts and E8 scalefmt`); `.168128` with 4-bit data requires
`sparseId == 0` ([`../instr/omma.md`](../instr/omma.md)).

The modifiers are one bit each rather than enums: `srcFmtA` is the `mode` bit [78],
`srcFmtB` the `op` bit [79], `scalefmt` the `memdesc` bit [82] and `scaleVectorSz` the
`nottid0` bit [83], decoded as E2M1/E0M3 and E8/UE4M3; `Re` [47:40], `Rh` [59:52] (with
reuse bit [51]) and `URi` [77:73]+[62:60] ([`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — e2m1 is packed 4 bits/element with no padding for
  `kind::mxf4`: sign bit 3, exponent bits 2-1 (bias 1), mantissa bit 0.  Probed values are
  `0x1 = 0.5` (subnormal), `0x2 = 1.0`, `0x6 = 4.0`, and the all-ones A·B sum over the 64
  k-products is 16 / 64 / 1024 respectively
  ([`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § OMMA.SF, run as
  [`test_omma.py`](../../../tests/asm_construct/test_omma.py)).
- **RTX 5090** — `2X` scaling is per 32-column block: **byte 0 of `Re` scales k 0..31 and
  byte 1 scales k 32..63**.  `Re = 0x017F7F80` gives `32·2 + 32·1 = 96`, a 2× scale gives
  128, and a zero scale gives 0 (`Rh` behaves likewise for B's two 32-row groups).
- **RTX 5090** — the `URi` selector is far more restricted here than on `QMMA.SF`: only
  `sel = 0` (byte-id 0) is legal, and other values fault `0x715`; `QMMA.SF` accepts
  `sel=0..3`.
- **RTX 5090** — the arithmetic is the GDFS path of the MMA-Sim model: exact fixed-point
  products, every 16 products summed with **F=35** fractional bits kept inside the group,
  E8M0 exponents added per 32-column block, aligned to `e_max`, RZ-truncated at F=35 and
  normalized to FP32 at bit 23.  The model is bit-exact on 32/32 random fragments, and the
  scale column is selected by the **A operand**, not by the nibble (a0×b0 → `Re` byte 0,
  a2×b1 → byte 1) ([`hmma_model.py`](../../../tools/hmma_model.py), `gdfs()`).
- **RTX 5090** — the SASS data bits [0:104] match nvcc's lowering of
  `mma.sync…kind::mxf4.block_scale.f32.e2m1.e2m1.f32.ue8m0` (`0x7ff0ff020404747f`,
  [`test_omma.py`](../../../tests/asm_construct/test_omma.py)).
- **RTX 5090** — the result is read only after NOP padding in the harness, consistent with
  the non-scoreboarded tensor-result rule measured for HMMA/QMMA/IMMA (at least 16 NOPs):
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission.
- **Not measured**: OMMA's admission/occupancy, its `E0M3`/`UE4M3` modifier combinations,
  and the `omma_sp_scale_` sparse path.
- **RTX 5090 (GB202, sm_120)** — `OMMA.SF.16864.F32.E2M1.E2M1.E8.2X` executes on GB202 silicon (`E2M1` `1.0`, `E8` scale `1.0`, `K=64` → exact `64.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
