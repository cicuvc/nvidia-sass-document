## Semantics

**FP32 multiply by a self-encoded 32-bit immediate:** `Rd = Ra * Sb`, `Sb` a raw FP32 pattern
in [63:32].  The mined class (`fmul32i_`, ALT, opcode 0x820) is the only form — no register,
uniform-register or const-bank sibling — and `Ra` keeps its `-`/`||` modifiers.

Relative to `fmul__RIR_RI` the `_32I` class drops `Scale`: `cop` [86:84] is fixed to 4
(`noscale`) and `rnd` [79:78] to 0, while `fmz` [80],[76] (nofmz/FMZ/FTZ) and `sat` [77] stay
programmable.  The sm_90 dump carries the same single class with the same fixed fields, so
the sm_120 shape is unchanged and FMUL32I stays a distinct mnemonic over the FMUL encoding
0x820.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FMUL32I` is one of the six dynamically measured FP32
  FMA-Lite producers and shares the FADD matrix exactly: ready at gap 2 to ALU Lite, ALU
  Heavy, FMA Lite and FMA Heavy, gap 1 reading the old destination
  ([`fmalite_latency.md`](../fmalite_latency.md) § Scope / § FP32 FMA-Lite operations).  The
  probe body is `FMUL32I R40, R24, 0f40000000` in
  [`probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py).
- **RTX 5090** — no add/multiply/fused/immediate difference is visible at the result-ready
  boundary: "No distinction is visible between add, multiply, fused multiply-add, and
  immediate forms at the result-ready boundary".
- **RTX 5090 (pipe level, applies here)** — the FP32 FMA-Lite body accepts at least 1
  inst/clock when RF reads permit and exposes 5 effective outstanding admission credits per
  subcore ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § FP32 lighter pipe;
  [`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).  A
  predicated-off packed-FP16 stream serializes with it near four clocks
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Refined family sharing).
- **Not measured**: no arithmetic bit-level test covers the `_32I` spelling — the 268/268 FMUL
  rounding/scale verification runs the register form — and the `FMUL32I`↔`FMUL` relationship
  stays unexamined ([`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `FMUL32I` and `FMUL32I.SAT` (`[0.0, 1.0]` clamping) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
