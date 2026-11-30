## Semantics

**FP32 two-operand multiply:** `Rd = Ra * Rb`, with no C operand (`ISRC_C_SIZE = 0`); both
sources accept `-`/`||` and `RZ` reads as +0.0.  FMUL is the only member of this group with a
3-bit `scale` field [86:84]: `noscale`(4), `M2`/`M4`/`M8` (×2/×4/×8) and `D2`/`D4`/`D8`
(÷2/÷4/÷8), on top of `fmz` [80],[76] = nofmz/FMZ/FTZ, `rnd` [79:78] and `sat` [77].  Because
the second operand is B, the uniform form is `RUR` and the immediate form is `RIR` — the
mirror of FADD's `RRU`/`RRI`.

The dumped sm120 encoding has the register (`fmul__RRR_RR`, 0x220), Sb-immediate
(`fmul__RIR_RI`, 0x820) and uniform-register (`fmul__RUR_RU`, 0x1c20) forms — 3 CLASS.  The
sm_90 dump's const-bank classes (`fmul__RCR_RC`, `fmul__RCxR_RCx`) are absent from the sm_120
dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 268/268 cases OK for `FMUL` against the model
  `fma32(a, b, +0)` with the exact-zero sign forced to the product sign: one rounding of the
  exact 48-bit product, RN/RM/RP/RZ per IEEE 754-2019 4.3.3
  ([`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Verified (SM120 bit-level verification,
  2026-08)).
- **RTX 5090** — the zero-sign rule differs from FMA: FMUL keeps the *product* sign for a ±0
  result (`-2*+0 = -0`, `+0*-0 = -0`, `-0*-0 = +0`) in every rounding mode, so the
  `fma32(a,b,+0)` shortcut has to be corrected for it.
- **RTX 5090** — `.scale` is exact power-of-2 scaling of the result (M2/M4/M8 ×2/×4/×8,
  D2/D4/D8 ÷2/÷4/÷8) with no rounding introduced (`FMUL.D2 1*2 → 1.0`); `.FMZ` behaves as
  `.FTZ` (flushes denormal inputs and result); NaN canonicalizes to `0x7fffffff`.
- **RTX 5090** — forwarding and throughput are shared with FADD: gap 2 to all four consumer
  leaves with gap 1 stale ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite
  operations); the FP32 FMA-Lite body accepts at least 1 inst/clock when RF reads permit
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § FP32 lighter pipe) and its
  homogeneous admission exposes 5 effective outstanding credits per subcore
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: which PTX construct produces `D2/D4/D8/M2/M4/M8`, and the const-bank
  forms, which the sm_120 dump does not carry
  ([`sm90/instr/fmul.md`](../../sm90/instr/fmul.md) § Open questions).
