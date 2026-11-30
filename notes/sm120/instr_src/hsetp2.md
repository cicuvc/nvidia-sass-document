## Semantics

**Packed FP16x2 compare-to-predicate:** this one has no register destination at all
(`IDEST_SIZE = 0`, the `Rd` field at [23:16] is a gap) — the comparison lands in the predicate
file.  Per lane `Pv = (Ra.h0 <cmp> Rc.h0)` and `Pv+1 = (Ra.h1 <cmp> Rc.h1)`, with `Pu` as the
first per-lane predicate slot and a third output `Pp` for the uniform-scale result.  `H_AND`
[71] replaces HSET2's `bval` and AND-reduces the two lane bools instead of writing them
separately; `bop` [70:69] is present on the base CLASSes and dropped by the `noBop` ALTs.
`cmp` [79:76] is the same 4-bit FCMP set, `ofmt` [65:64] admits `F16_V2`/`BF16_V2`, `ftz` is
[80], and both `Ra` and the `iswzB_as_C` slot take negate/absolute plus a swizzle.

The sm_120 dump keeps `RR` 0x234, `RI` 0x434 and `RU` 0x1e34 in four families (base, `fixed`,
`noBop`, `noBop_fixed`) = 12 CLASS; the sm_90 const-bank forms `RC` 0x634 and `RCx` 0x1634 are
absent from it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the default (non-`H_AND`) form writes the two lanes separately:
  `P0` is the lane-0 compare and `P1` the lane-1 compare — `LT (T,T)` → `P0`∧`P1` true,
  `LT (T,F)` → `P0` true, `P1` false (verified with predicated MOVs)
  ([`sm90/instr/hsetp2.md`](../../sm90/instr/hsetp2.md) § Verified: semantics verified (SM120)).
- **RTX 5090** — `.H_AND` sets `P0` to the AND of both lane bools while `P1` still carries the
  other lane's bool per the ISWZ swizzle: `H_AND (T,T)` → `P0` true, `H_AND (T,F)` → `P0` false.
- **RTX 5090** — the full `cmp.bop` modifier is mandatory, e.g. `.LT.AND`; a plain `.LT` does not
  match and therefore does not assemble.
- **RTX 5090** — statically `fp16_pipe` but **measured `aluheavy`**, i.e. the packed
  compare/minmax body executes on ALU Heavy
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes).
- **RTX 5090** — being the only one of this batch that produces predicates, HSETP2 is measured on
  the predicate matrix, not the GPR one: as an arithmetic predicate producer it reaches the
  ALU-Heavy `P2R` loopback at **gap 2**, an ALU-Lite selector (`SEL ..., P0`) at 3 fine /
  **4 coarse**, and an instruction guard or CBU branch at 7 fine / **12 coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **Not measured on the sm_120 part**: the `RU`/`RI` forms and the `NUM`/`NAN`/`LTU`/`EQU`/
  `LEU`/`GTU`/`NEU`/`GEU`/`T`/`F` conditions; ptxas prefers an `HSET2` + `LOP3` pattern for
  predicate extraction, so no compiler vector exists for them.
- **RTX 5090 (GB202, sm_120)** — all 16 `FCMP` conditions (`F`–`T`, including ordered vs unordered NaN handling on both halfword lanes) verified ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
