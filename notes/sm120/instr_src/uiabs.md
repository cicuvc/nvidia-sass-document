## Semantics

**Uniform-datapath 32-bit absolute value:** `URd = |URb|`, or `|immediate|` in
`uiabs__URsIUR_I` with the 32-bit source in [63:32]. The encoding carries no arithmetic modifier
at all — only `Rd` [23:16] and `Rb` [39:32] plus the guard and scoreboard fields — so there is
no saturation, no width select and no source negate/absolute pair. `IDEST_SIZE` 32,
`ISRC_B_SIZE` 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`; the two CLASSes' SIDL names are the
register (`UIABS_URb`) and immediate (`UIABS_Imm`) source paths.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `IABS` documents exactly
this shape — "32-bit only", "No modifiers (no saturation, no size: strictly 32-bit)" and
`INT_MIN` wrapping to itself in two's complement
([`../../sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Semantics (verified)) — and its
uniform-register *source* form was silicon-verified on SM120 (same note § Verified: RUR form
silicon-verified (SM120)). The wrapping behaviour is the scalar instruction's; the uniform
`UIABS` itself was never read back.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock
  timing boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090** — the probe spelling is `UIABS URd, UR8`; the sweep keeps every destination dead,
  so no `UIABS` result reaches a consumer in the timed body
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — as a fixed UDP operation it pays the shared URF row service: one 128-bit row
  per clock per subcore, with same-subcore UR-source `IADD3`/`FFMA`/MIO conversions/`LDS [R+UR]`
  delaying a three-row sensor even when false-predicated (same note § INT, FP, and MIO consumers
  meet at the same URF read service).
- **Not measured on the RTX 5090 part** — no `UIABS` result, and no `UIABS`→`UIABS` dependency
  distance, is recorded anywhere; the only measured same-class UDP chain is `UIADD3`→`UIADD3` at
  minG 2 ([`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `abs(-42) = 42`, `abs(42) = 42`, and `abs(0x80000000) = 0x80000000` (wrapping two's complement) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
