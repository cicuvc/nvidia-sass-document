## Semantics

**Packed float↔float converter on the integer pipe:** F2FP converts *element pairs* held in one
32-bit register — two f32 to a packed f16/bf16/fp8/MX pair, or packed 8/4-bit sources to
f16x2/bf16x2 — as a coupled `int_pipe` op with no MUFU dispatch
([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Semantics).

| field | bits (sm_120) | meaning |
|---|---|---|
| `merge` | [90:89],[78:78] | 0 `PACK_AB` (two f32 → pair), 1 `MERGE_C`, 2 `UNPACK_B` (8/4-bit src → f16x2/bf16x2), 3 `PACK_B` (f32 → TF32), 4 `UNPACK_B_MERGE_C`, 5 `PACK_AB_MERGE_C` |
| `dstfmt` / `srcfmt` | [87:85],[76:76] / [83:82],[74:73] | destination F16=0, BF16=1, E0M3=2, E2M1=3, TF32=5, E2M3=6, E3M2=7, E5M2=8, E4M3=9, E3M4=10, S2_6=11, E8=12; source F32, F16, E5M2, E4M3 plus the MX codes for the 4-bit family |
| `rndMode`, `relu`, `satfinite` | [81:79], [75], [77] | RN=0 (only legal value on the 8-bit families) or RZ=3; negatives → +0.0; saturate to finite — `SATNARROW` is the mx8-only narrowing form |
| `extract`, `selB`, `iswzC` | [72]/[88], [88]/[72], [26:24] | `.H0`/`.H1` half select, `.B0`–`.B3` byte select (4-bit upconvert), lane swizzle on the `_scale` operand C |

The sm_120 dump has **71 CLASS**; `dstfmt`/`srcfmt` widened to 4 bits (sm_90 had 3 and 2) for the
new formats: **`.E2M1` (MXFP4)** in the 4-bit up/downconvert families, **`.S2_6` (MX8)** in the
`SATNARROW` downconvert families, plus the MX/E8 codes and the `_scale` families taking a `ue8m0`
block scale in `Sc`/`URc`/`Rc`.  Hopper's `E6M9` (value 2) is gone, and the sm_90 const/cx shapes
are removed, leaving 5 (`RRR`, `RRI`, `RIR`, `RUR`, `RRU`), only 3 for base/tf32/upconvert
([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § sm90 vs sm120 (and sm100) differences).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_f2fp.py` runs 41 hand-assembled cases,
  42/42 including probes, bit-exact against the reference model.  Probed formats: `F16`/`BF16` and
  `SATFINITE.E4M3/E5M2` on `F32.PACK_AB`(`_MERGE_C`, ±`.RELU`), `F16.UNPACK_B`/`_MERGE_C` from
  `E4M3`/`E5M2`, `TF32.F32.PACK_B`, and the 4-bit `E2M1` `PACK_AB_MERGE_C`/`UNPACK_B[.B0..B3]`
  ([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Silicon-verified semantics (sm120 / RTX 5090)).
- **RTX 5090** — `Ra` is the upper lane, `Rb` the lower; f32→f16 NaN → `0x7FFF`, bf16 NaN →
  `0x7FC0`, fp8 NaN → `0x7F` (sign ignored); ±inf/overflow under `.SATFINITE` → ±maxnorm
  (`0x7E/0xFE`, `0x7B/0xFB`); `.RELU` → **+0.0** before rounding; `-0.0` → `0x80` preserved;
  subnormal f32 input flushes to ±0.
- **RTX 5090** — all three merge families land the conversion in `Rd[15:0]` with
  `Rd[31:16] = extract==H1 ? Rc[31:16] : Rc[15:0]`.  `TF32.F32` rounds **to nearest**
  (`1.0+3·2^-12` → `1.0+2^-10`), not truncating, though ptxas folds `cvt.rna.tf32` into a
  `LOP3 & 0xffffe000`; MXFP4 really executes — `E2M1.F32.PACK_AB_MERGE_C` puts a nibble pair in `Rd[7:0]`.
- **RTX 5090** — pipe-level: ALU Heavy (+128 on the `aluheavy` counter), 3 fine / **4 safe
  coarse** to ALU-Lite and FMA-Lite consumers, about 0.5 inst/clock before RF-source costs
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and execution pipes).
- **H20 (sm_90)** — `E6M9` was silicon-verified on Hopper (34/34): bias-31, 6-bit exponent,
  9-bit mantissa, 1.0 → `0x3E00`, RNE ties-to-even, input FTZ, `.SATFINITE` max `0x7DFF`, and
  every shared behaviour tested on both H20 and the RTX 5090 is bit-identical
  ([`sm90/instr/f2fp.md`](../../sm90/instr/f2fp.md) § Hopper-only: E6M9 — silicon-verified on H20).
- **Not probed**: the `_scale` (`ue8m0`) families, the `E0M3`/`E2M3`/`E3M2`/`E3M4`/`E8` codes, the mx8 `SATNARROW` downconvert and `iswzC`.
- **RTX 5090 (GB202, sm_120)** — MX8/FP6/UE8M0 formats verified: `E2M3` (`0x08`/`0x10`, `.SATFINITE` `0x1f`/`0x3f`), `E3M2` (`0x0c`/`0x10`, `.SATFINITE` `0x1f`/`0x3f`), and `E8` (`RP` `0x7f`/`0x81`, `RZ` `0x7f`/`0x80`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
