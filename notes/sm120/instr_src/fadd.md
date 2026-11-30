## Semantics

**FP32 two-operand add:** `Rd = Ra + Rc`.  The dump declares no B operand (`ISRC_B_SIZE = 0`),
so the second source is the C slot at [39:32] — the position FFMA uses for Rb — with its
negate/absolute bits at [63]/[62] rather than [75]/[74].  Each source accepts `-` and `||`;
`RZ` reads as +0.0.  Modifiers: `ftz` [80], `rnd` [79:78] = RN/RM/RP/RZ, `sat` [77]; FADD has
FTZ only and no FMZ field, unlike FMUL/FFMA.

The dumped sm120 encoding has the register (`fadd__RRR_RR`, 0x221), Sc-immediate (`fadd__RRI_RI`,
0x421) and uniform-register (`fadd__RRU_RU`, 0x1e21) forms — 3 CLASS.  The sm_90 dump's
const-bank classes (`fadd__RRC_RC`, `fadd__RRCx_RCx`) are absent from the sm_120 dump.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_fmul_fadd.py` (shared with FMUL)
  reports 268/268 cases OK against the model `fma32(a, 1.0, c)`: one rounding of `Ra + Rc`,
  RN/RM/RP/RZ per IEEE 754-2019 with ties to even ([`sm90/instr/fadd.md`](../../sm90/instr/fadd.md)
  § Verified (SM120 bit-level verification, 2026-08)).
- **RTX 5090** — zero-sum sign: exact cancellation `a == -c` gives +0, **-0 under RM**;
  `+0 + -0` gives +0 under RN/RZ/RP, -0 under RM.  `.FTZ` flushes denormal inputs and the
  denormal result sign-preserving; NaN canonicalizes to `0x7fffffff` (incl. `inf + -inf`);
  denormal + denormal is exact (`2^-149 + 2^-149 = 2^-148`), and `2^-63 + 2^-86` is `2^-63 + 1ulp`.
- **RTX 5090** — forwarding: ready at gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy
  consumers, gap 1 still reading the old destination; the static table's 5 to FXU and 4 to
  FMAI/IMAD consumers stay conservative metadata ([`fmalite_latency.md`](../fmalite_latency.md)
  § FP32 FMA-Lite operations).  FADD→FADD measures `minG=2` against a spec 4, FADD→IADD3 2
  isolated / 3 in the combined layout ([`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md)
  § GPR-domain: int_pipe / fmalighter_pipe).
- **RTX 5090** — a single-warp 1E+1O `FADD` stream runs ~1.08 clocks/instruction, an all-even
  stream ~2.81, and two same-subcore `FADD RZ` streams cost 4.30--4.42 clocks/instruction each;
  the same runs count FADD on `fmalite` with no math-pipe throttle above the idle residue
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Single-warp reuse
  discriminator / § Cross-warp half-slice discriminator).  Homogeneous FMA-Lite admission
  exposes 5 effective outstanding credits per subcore, the same window as ALU-Lite
  `FMNMX/FSEL/FSET/FSETP` ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths).
- **Not measured on the sm_120 part**: the const-bank (`RRC`/`RRCx`) forms, which the sm_120
  dump does not carry.
