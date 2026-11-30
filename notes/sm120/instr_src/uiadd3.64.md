## Semantics

**64-bit uniform add over uniform-register pairs:** `{URd,URd+1} = {URa,URa+1} +
{URb,URb+1} + {URc,URc+1}`, with the same two-stage carry convention as `UIADD3` — `UPu` =
carry of the first stage, `UPv` = carry of the second — and the same `[-]`/`[~]` source
modifiers.  Every uniform operand is a pair, so a misaligned `URd`, `URa`, `URb` or `URc`
raises `MISALIGNED_REG_ERROR`, and the destination bound is the pair upper bound rather than
the last UR.  The `.X` overlay adds `UPp`/`UPq` carry-ins.

Four CLASSes over `0x1297` (register middle source) and `0x1897` (immediate middle source),
each plain and `.X`.  The immediate CLASS keeps a 32-bit middle source (`ISRC_B_SIZE` is 32 or
64), widening it into the 64-bit sum.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — no functional reference test covers the `.64` form
  (`test_uiadd3.py` only encodes the 32-bit classes); the measured evidence is that the
  hand-assembled form executes and reaches the same rate
  ([`test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py),
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202)** — pipe level: `UIADD3.64` is one of the 46 forms in the coupled-UDP
  sweep, where 256 independent operations take exactly 261 clocks, so the two-word result
  retains the one-op/clock slope
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **sm_90 (CUDA 13.1 compiler output)** — the `.64` form is never selected for 64-bit uniform
  adds; ptxas instead chains 32-bit `UIADD3` with a `UIADD3.X` carry op
  ([`sm90/instr/uiadd3.md`](../../sm90/instr/uiadd3.md) § Empirical confirmation).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: exact 64-bit three-input addition (`0x1297`) with two-stage carry predicates `UPu`/`UPv` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
