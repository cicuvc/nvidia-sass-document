## Semantics

**FP32 swizzle-add:** `Rd = s_a·Ra + s_b·Rc`, where the per-quad-lane signs come from the
`npCtrl` operand: an immediate pattern in the `Rb` slot [39:32], not a register read (the
dumped CLASS declares no B source operand).  It renders as an 8-character `P`/`N`/`Z` string
= four base-4 pairs (`PP`=0, `PN`=1, `NP`=2, `ZP`=3); `lane%4` selects pair *k*, and pair
*ab* means *a* scales `Ra`, *b* scales `Rc` (`P`=+1, `N`=-1, `Z`=0).

Modifiers: `rnd` [79:78] (`Round1` = RN/RM/RP/RZ), `ftz` [80], and a two-bit `div` field
[81]+[77] that is not cosmetic: the dump spells the clear state `/DIV("nodiv")`, the measured
compute spelling is `.NDV` (the [77] `ndv` bit of the sm_75 dump) and the graphics spelling is
`.DXY` (both bits).  One CLASS only — no const-bank, immediate or uniform form — and the
cross-lane pixel-quad routing `npCtrl` presumably addresses is unreachable from compute.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — a clean hand-built ELF (`S2R` lane id + per-lane `LDG` of
  `Ra`/`Rc`) shows the `div` field as the master switch: `FSWZADD` without `.NDV` writes
  **0.0** for every tested `npCtrl` and modifier combination, while `FSWZADD.NDV` computes
  `Rd = s_a·Ra + s_b·Rc`, purely lane-local
  ([`sm90/instr/fswzadd.md`](../../sm90/instr/fswzadd.md) § Verified (SM120 empirical)).
- **RTX 5090** — the per-quad-lane pair semantics hold on hardware: `PPPPPPPP` = `Ra+Rc`,
  `NPPNNPPN` = `-Ra+Rc` / `+Ra-Rc` alternating per lane, `NPNPNPNP` = `Rc-Ra`, `ZPZPZPZP` =
  `Rc`; eight-lane power-of-two vectors give 15, -30, 60, -120, 240, -480, 960, -1920
  ([`test_fswzadd.py`](../../../tests/asm_construct/test_fswzadd.py)).
- **RTX 5090** — `Round1` behaves (1e8+1 → 100000000 at RN, 100000008 at RP, 100000000 at
  RM, ulp=8), `.FTZ` flushes denormals (1e-40 → 0) and NaN/Inf propagate
  ([`sm90/instr/fswzadd.md`](../../sm90/instr/fswzadd.md) § Verified (SM120 empirical)).
- **RTX 5090** — result readiness: `FSWZADD` reaches all four consumer leaves at gap 2 and,
  unlike `IDP`/`IMAD`/`IMUL`, does **not** expose the early `Ra` payload an underscheduled
  ALU-Heavy consumer reads ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary
  32-bit result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, nothing on ALU
  Heavy, ALU Lite or FMA Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § FMA Heavy subpipe of physical Shared FMA Heavy); family admission about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **RTX 5090 (GB202, sm120 fragment shader)** — the graphics compiler emits `FSWZADD.DXY`
  as the final quad combine behind `dFdx`/`dFdy`: X = `PNNPPNNP`, Y = `PNPNNPNP`, `DXY` sets
  both `div` bits [81]/[77], and `fwidth` is `abs(dFdx) + abs(dFdy)`
  ([`sm75/instr/fswzadd.md`](../../sm75/instr/fswzadd.md) § Graphics derivative semantics).
