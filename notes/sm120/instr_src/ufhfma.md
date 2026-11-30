## Semantics

**Uniform-datapath half-precision fused multiply-add:** `@UPg
UFHFMA.<F16|BF16>.<rnd>.<sat> URd, URa.H0|H1, URb.H0|H1, URc` is the F16/BF16 sibling of
`UFFMA`'s three-source FMA.  It shares `UFFMA`'s opcode; [81] is fixed to 1 and [82] carries
`mode16` (`DSTFMT_F16_BF16`, F16=0/BF16=1).  Unlike `UFHADD` it selects a half on *both*
multiplicand sources: `extract_a` [83] and `extract_b` [84] (the dump's `nottid0`/`clear`
slots, `EXTRACT` H0=0/H1=1); the addend `URc` has only absolute [74] / negate [75].  `rnd`
[79:78] (field name `stride`, RN=0/RM/RP/RZ), `sat` [77] (field name `ntz`), and `fmz`
[80],[76] is fixed 0 — so this class has no `.FTZ`/`.FMZ` spelling, whereas `fmz` is a real
field on `UFFMA`.  `SIDL_NAME` is `SIDL_NAMES@UFFMA_URb_URc`.

One CLASS, all three sources uniform registers (no immediate form), `IDEST_SIZE` 32, pipe
`udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only ([`index.md`](../index.md) §
Blackwell-only instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — it is also one of the eight mnemonics in the instruction-by-instruction mixed
  stream (`UIADD3`, `UIMAD.HI`, `USHF`, `UFFMA`, `UFHFMA`, `UF2IP`, `UISETP`, `UPLOP3`) that
  takes the same 261 clocks for 256 instructions; the note concludes that "switching among
  integer, float, conversion and predicate functions introduces no observable mode-change
  bubble" (same section).
- **RTX 5090** — the probe spelling is `UFHFMA.F16 URd, UR8, UR9, UR10`: `.F16`, all three
  sources in one URF row, and no `H0`/`H1` suffixes, so both half-select fields run at their
  default ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part** — the arithmetic: single rounding, `.SAT`, `BF16` and the
  two half selects are unverified for `UFHFMA`, and no result is ever read.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` `URa * URb + F32 URc → F32 URd` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
