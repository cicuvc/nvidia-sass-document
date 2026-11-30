## Semantics

**Uniform-datapath packed min/max:** `URd = min|max(URa, URb|Sb)` with a uniform predicate input
`UPp` ([89:87], negate at [90]) selecting the sense — `UPp = 1` (`UPT`) = **MIN**, `UPp = 0`
(`!UPT`) = **MAX** — matching scalar `VIMNMX` and `UIMNMX`. Unlike `UIMNMX`, there is no
predicate output and no force-select input. `fmt` (slot `pmode`, [74:72]) is `FMT_vimnmx`:
`U32`, `S32`, `U16x2`, `S16x2`, `U8x4`, `S8x4` — each lane is compared independently in its own
signedness and width. `relu` is bit [76] (allowed on signed formats only) and clamps each negative
result lane to `0` (`max(min|max(a_i, b_i), 0)`). Two CLASSes: three-register (`0x124a`), and
`URa` with a 32-bit immediate in [63:32] (`0x184a`). `IDEST_SIZE` 32, `ISRC_A_SIZE`/`ISRC_B_SIZE`
32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

`UVIMNMX` is the uniform mnemonic ptxas emits in descriptor range-policy lowering:
`UVIMNMX.S32 UR10, UR4, 0xc` (with `!UPT` hidden), i.e. `UR10 = max(UR4, 12)`
([`../../sm90/instr/ldg.md`](../../sm90/instr/ldg.md) § Semantics).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock
  timing boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090** — the probe spelling is `UVIMNMX.U8x4 URd, UR8, UR9, UPT`, the packed 4×8 form
  with both sources in the single row UR8--UR11 and the predicate destination disabled
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional verification across all 6 legal formats
  (`U32`/`S32`/`U16x2`/`S16x2`/`U8x4`/`S8x4`), both `UPT` (MIN) and `!UPT` (MAX) polarities,
  `.RELU` per-lane clamping to `0` on signed formats, and the 32-bit immediate form matches the
  per-lane model above bit-for-bit
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **Not measured on the RTX 5090 part** — `UVIMNMX` dependency distance (the only measured
  same-class UDP chain is `UIADD3`→`UIADD3` at minG 2,
  [`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).
