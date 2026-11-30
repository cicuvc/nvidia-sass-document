## Semantics

**Uniform-datapath FP32 select:** `@UPg UFSEL.FTZ URd, URa, URb, [!]UPp` forwards one of two
uniform-register sources to a uniform-register destination under a *uniform predicate source*.
The operand shape is the integer uniform select's with float source modifiers added: `URd`
[23:16]; `URa` [31:24] with absolute [73] / negate [72]; `URb` [39:32] with absolute [62] /
negate [63]; the select predicate is `Pp` [89:87] with its invert bit `[!]` at [90], and the
instruction guard `UPg` [14:12]/[15] is a separate predicate.  `ftz` is [80]; there is no
comparison field anywhere in the class, so the predicate is the only select control the dump
provides.

Two CLASS: the register form and an `Sb` form whose second source is a float immediate at
[63:32].  `IDEST_SIZE` 32, pipe `udp_pipe`, `INST_TYPE_COUPLED_MATH`.  Blackwell-only: absent
from the sm_90 dump ([`index.md`](../index.md) § Blackwell-only instructions), which also
records that the sm_90 uniform ALU has no FP half.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms for which 256 independent
  operations take exactly 261 clocks, the common `T(N) = N + 5` slope; it sits in the sweep's
  "floating point" row with `UFADD`, `UFMUL`, `UFFMA`, `UFMNMX` and `UFSET`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSEL URd, UR8, UR9, UPT`: both sources inside one
  row and the predicate disabled with `UPT`, so the timed body isolates UDP admission
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).  On the
  read side distinct source rows, not operand count, are the limit — about 0.5 inst/clock for
  two rows and about 0.333 for three (same note § Uniform RF is organized as 20 rows of four
  32-bit words).
- **RTX 5090** — the measured select direction belongs to the integer sibling
  [`USEL`](../../sm90/instr/usel.md): `URd = UPp ? URa : URb`, `[!]UPp` included, correct in the
  32-bit form.  No equivalent test exists for `UFSEL`.
- **Not measured on the sm_120 part** — every `UFSEL`-specific result: the source polarity for
  `UPp`/`!UPp`, the `Sb` immediate form and `.FTZ`; the probe never reads a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `UPT` selects `URa`, `!UPT` selects `URb`, and `.FTZ` flushes subnormal output to `0.0` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
