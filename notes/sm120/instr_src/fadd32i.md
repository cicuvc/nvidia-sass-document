## Semantics

**FP32 add with a self-encoded 32-bit immediate:** `Rd = Ra + Sc`, `Sc` a raw FP32 pattern in
[63:32].  `Ra` keeps its `-`/`||` modifiers and `RZ` reads as +0.0; the immediate is the only
second source — the class has no register, uniform-register or const-bank sibling.

The mined class (`fadd32i_`, ALT, opcode 0x421) carries `ftz` [80] and nothing else: `rnd`
[79:78] and `sat` [77] are hard-wired to 0 (`stride`/`ntz` = `*0`), so there is no
rounding-mode or saturation spelling on this mnemonic — unlike `fadd__RRI_RI`, which exposes
`/Round1` and `/SAT` over the same immediate field.  The sm_90 dump has the same single class
with the same fixed fields, so the sm_120 shape is unchanged; FADD32I remains a distinct
mnemonic over the FADD encoding 0x421.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FADD32I` is one of the six dynamically measured FP32
  FMA-Lite producers (`FADD FADD32I FFMA FFMA32I FMUL FMUL32I`) and has *exactly* the same
  matrix as FADD: ready at gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy, with gap 1
  reading the old destination ([`fmalite_latency.md`](../fmalite_latency.md) § Scope /
  § FP32 FMA-Lite operations).  The probe body is `FADD32I R40, R24, 0f3f000000` in
  [`probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py).
- **RTX 5090** — no add/multiply/fused/immediate difference is visible at the result-ready
  boundary: "No distinction is visible between add, multiply, fused multiply-add, and
  immediate forms at the result-ready boundary", so the immediate form inherits FADD's bypass
  point rather than a later one.
- **RTX 5090 (pipe level, applies here)** — the FP32 FMA-Lite body accepts approximately one
  instruction per clock when source reuse leaves at most one operand in each parity bank, and
  its homogeneous admission exposes 5 effective outstanding credits per subcore (measured
  with `FFMA`, `FADD`, `FMUL` as representatives)
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § FP32 lighter pipe;
  [`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — a predicated-off packed-FP16 stream and every tested fmalighter stream
  (FADD, FFMA, IMAD) mutually serialize near four clocks, an early steering/mode constraint
  in front of execution, so an FP16 stream co-resident with `FADD32I` costs more than the
  pure RF-collection model predicts
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Refined family sharing).
- **Not measured**: no arithmetic bit-level test targets the `_32I` spelling — the 268/268
  FADD rounding verification runs the register form — and the sm_90 note records the
  `FADD32I`↔`FADD` relationship as not explored
  ([`sm90/instr/fadd.md`](../../sm90/instr/fadd.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `FADD32I R11, R8, 0f3fc00000` (`2.5 + 1.5 = 4.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
