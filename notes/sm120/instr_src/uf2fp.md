## Semantics

**Uniform-datapath packed float→float conversion:** converts one or two uniform float sources
into packed narrow floats (`F16`, `BF16`, `TF32`, `E4M3`, `E5M2`) and, in the merge modes,
combines the result with a selected half of `URc` (`URd`'s old value is **never** read — every
form writes a full 32-bit `URd`).  The 22 dumped CLASSes cover five families:

- **`PACK_AB`** (`F16.F32`, `BF16.F32`): `URd = (cvt(URa) << 16) | cvt(URb)` — `URa` in the
  upper half `[31:16]`, `URb` (or `Sb`) in the lower half `[15:0]`.  Supports `.RN`/`.RZ`,
  `.RELU` (clamps negative to `+0.0`), and `.SATFINITE` (clamps overflow to max finite, e.g.
  `±65504` = `0x7bff`/`0xfbff` for `F16`).
- **`MERGE_C`** (`F16.F32`, `BF16.F32`): converts `URb` (or `Sb`) into `URd[15:0]` and copies
  the selected 16-bit half of `URc` into `URd[31:16]`: `.H0` → `((URc & 0xFFFF) << 16) | cvt(URb)`,
  `.H1` → `(URc & 0xFFFF0000) | cvt(URb)`.
- **`PACK_B`** (`TF32.F32`): rounds F32 `URb`/`Sb` to TF32 (10-bit mantissa, clearing bits
  `[12:0]`) under `.RN` or `.RZ`.
- **`PACK_AB_MERGE_C`** (`E4M3.F32`, `E5M2.F32`): converts `URa` → `[15:8]` and `URb` → `[7:0]`
  and fills `[31:16]` from `URc.H0` (shifted left 16) or `URc.H1` (kept in place).  Without
  `.SATFINITE`, overflow yields `0x7f` (NaN) in `E4M3` and `0x7c` (+Inf) in `E5M2`; with
  `.SATFINITE`, `E4M3` clamps to `±448` (`0x7e`/`0xfe`).
- **`UNPACK_B_MERGE_C`** (`E4M3.F16`, `E5M2.F16`) and **`UNPACK_B`** (`F16.E4M3`, `F16.E5M2`):
  `UNPACK_B_MERGE_C` downconverts packed `F16x2` in `URb` (`H1` → `[15:8]`, `H0` → `[7:0]`) and
  merges `URc.H0`/`H1` into `[31:16]`; `UNPACK_B` extracts two FP8 bytes from `URb.H0` (`[15:0]`)
  or `URb.H1` (`[31:16]`) and upconverts to packed `F16x2` in `URd`.

Format and mode fields: `dstfmt` [77:75] (`DSTFMT_uf2fp`, default F16 per the ALT classes),
`srcfmt` [85:84] (`Float32`, default F32), `merge` [90:89]+[78] (3 bits), `rndMode` [81:79]
(`RNDMODE_RN_RZ`, default RN; the 8-bit families carry `RNONLY`), `extract` [72] (HSEL, default
`H0`), plus `relu` [74] and `satfinite`.  `IDEST_SIZE` 32, sources 32-bit, `udp_pipe`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2FP` is in the conversion row of the 46-form sweep: 256
  independent operations in exactly 261 clocks, one per clock after a five-clock timing boundary,
  and "all tested conversion forms" retain that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202, sm_120)** — all five mode families (`PACK_AB`, `MERGE_C`, `PACK_B` TF32,
  `PACK_AB_MERGE_C`, `UNPACK_B_MERGE_C`, `UNPACK_B`) across `F16`, `BF16`, `TF32`, `E4M3`, and
  `E5M2`, together with `.H0`/`.H1` lane selection, `.RN`/`.RZ`, `.RELU`, and `.SATFINITE`, are
  silicon-verified against the full-32-bit write model above — `MERGE_C` reads the upper half
  strictly from `URc`, never from the prior `URd`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
