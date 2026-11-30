## Semantics

**Packed FP16x2 compare-and-set:** per halfword lane,
`Rd.hN = (Ra.hN <cmp> Rc.hN) ? true_val : false_val`.  `cmp` [79:76] is the full 4-bit FCMP set
(F, LT, EQ, LE, GT, NE, GE, NUM, NAN, LTU, EQU, LEU, GTU, NEU, GEU, T).  `bval` [71] selects the
true/false representation (`BM` = bool mask, `BF` = bool float); `bop` [70:69] selects how the
two per-lane bools are combined (AND/OR/XOR), and the separate `noBop` ALT CLASSes drop that
field entirely.  `ftz` is [80], `ofmt` is 2 bits but sits at [65:64] — *not* at HFMA2/HADD2's
[85],[78] — and admits `F16_V2`/`BF16_V2`.  `Ra` and the `C` operand (the `iswzB_as_C` slot)
both take negate/absolute and their own swizzle.  A third predicate output `Pp` carries the
uniform-scale compare result.

The sm_120 dump keeps `RR` 0x233, `RI` 0x433 and `RU` 0x1e33 in four families (base, `fixed`,
`noBop`, `noBop_fixed`) = 12 CLASS; the sm_90 const-bank forms `RC` 0x633 and `RCx` 0x1633 are
absent from it.  ptxas always emits `Bop = AND`, `BVal = BF`, `Pp = PT`, i.e. `setp.{cmp}.f16x2` → `HSET2.BF.{CMP}.AND Rd, Ra, Rc, PT`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `BVal` on this chip is **not** what the encoding table implies:
  `BM` (default) gives true = **`0xffffffff`** and false = 0, while `BF` gives true =
  **`0x3c003c00`** (= 1.0 as 2×fp16) and false = 0
  ([`sm90/instr/hset2.md`](../../sm90/instr/hset2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `Bop` does not match its enum names either (default `H1_H0`, per-lane bools
  `b0`/`b1`): `AND` is per-lane passthrough (`h0=b0`, `h1=b1`, no combine), `OR` is always true
  (`0xffffffff`) regardless of the inputs, and `XOR` is per-lane NOT (`h0=¬b0`, `h1=¬b1`).  With
  explicit `H0_H0` so both lanes compute one bool `b`: `AND(b,b)=b`, `OR(b,b)=T`, `XOR(b,b)=¬b`.
  Treat this as observed hardware behaviour — the `bop` field values are correctly encoded.
- **RTX 5090** — ISWZ works on both operands (A and the `iswzB_as_C` slot); the `EQ`, `GE`, `GT`,
  `NE`, `LT` and `LE` variants all function, and `FTZ` flushes denormals.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**: packed compare/minmax
  executes on ALU Heavy, so the static `FP16_OPS` latency row is a separate conservative
  classification, not the execution pipeline
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — as an ALU-Heavy GPR producer HSET2 is visible to a same-leaf (`IADD3`) consumer
  at **gap 2**, to an ALU-Lite consumer at 3 fine / **4 safe coarse**, and to an FMA-Lite
  consumer (`FADD Rd, result, RZ`) at **2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **Not measured on the sm_120 part**: the `RU`/`RI` forms and the `NUM`/`NAN`/`LTU`/`EQU`/
  `LEU`/`GTU`/`NEU`/`GEU`/`T`/`F` conditions — no compiler-generated vector exists for them.
