## Semantics

**Packed FP16x2 compare-and-set:** per halfword lane,
`Rd.hN = ((Ra.hN <cmp> Rc.hN) <bop> ([!]Pp)) ? true_val : false_val`.  `cmp` [79:76] is the full
4-bit FCMP set (`F, LT, EQ, LE, GT, NE, GE, NUM, NAN, LTU, EQU, LEU, GTU, NEU, GEU, T`).
`bval` [71] selects the per-halfword true/false representation: `BM` (default, bool mask:
`0xFFFF` / `0x0000` per lane) or `BF` (bool float: `0x3C00` = `1.0f16` / `0x0000` per lane).
`bop` [70:69] (`AND`/`OR`/`XOR`) combines each lane's compare result with the **input** predicate
`[!]Pp` (just like `FSET`/`ISET`), and the `noBop` ALT CLASSes drop `bop` and `Pp` (equivalent
to `.AND ..., PT`).  `ftz` is [80], `ofmt` sits at [65:64] (`F16_V2`/`BF16_V2`), and `Ra` and
`Rc` (the `iswzB_as_C` slot) both take negate/absolute and their own swizzle.

The sm_120 dump keeps `RR` 0x233, `RI` 0x433 and `RU` 0x1e33 in four families (base, `fixed`,
`noBop`, `noBop_fixed`) = 12 CLASS; the sm_90 const-bank forms `RC` 0x633 and `RCx` 0x1633 are
absent from it.  ptxas always emits `Bop = AND`, `BVal = BF`, `Pp = PT`, i.e.
`setp.{cmp}.f16x2` → `HSET2.BF.{CMP}.AND Rd, Ra, Rc, PT`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — full `BVal` (`BM`/`BF`) × `Bop` (`AND`/`OR`/`XOR`) × `Pp`
  (`PT`/`!PT`/`P0`/`!P0`) + `noBop` sweep confirms standard per-lane semantics:
  `lane_i = (Ra.h_i <cmp> Rc.h_i) <bop> ([!]Pp)`, producing `0xFFFF`/`0x0000` for `BM` and
  `0x3C00`/`0x0000` for `BF` ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
  (An earlier note called `Bop` anomalous because it only tested `Pp = PT` (= 1), for which
  `b AND 1 = b`, `b OR 1 = 1`, and `b XOR 1 = ¬b`.)
- **RTX 5090** — ISWZ works on both operands (A and the `iswzB_as_C` slot); the `EQ`, `GE`, `GT`,
  `NE`, `LT` and `LE` variants all function, and `FTZ` flushes denormals
  ([`sm90/instr/hset2.md`](../../sm90/instr/hset2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**: packed compare/minmax
  executes on ALU Heavy, so the static `FP16_OPS` latency row is a separate conservative
  classification, not the execution pipeline
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — as an ALU-Heavy GPR producer HSET2 is visible to a same-leaf (`IADD3`) consumer
  at **gap 2**, to an ALU-Lite consumer at 3 fine / **4 safe coarse**, and to an FMA-Lite
  consumer (`FADD Rd, result, RZ`) at **2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
