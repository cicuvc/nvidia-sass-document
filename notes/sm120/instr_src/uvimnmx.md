## Semantics

**Uniform-datapath packed min/max:** `URd = min|max(URa, URb|Sb)` with a single uniform predicate
output `UPp` ([89:87], negate at [90]) — unlike `UIMNMX` there is no second predicate slot and no
force-select input. `fmt` (slot `pmode`, [74:72]) is `FMT_vimnmx`: U32, S32, U16x2, S16x2, U8x4,
S8x4; `relu` is bit [76], and the dump only allows `.RELU` for a signed format
("`.RELU` may only be specified if `.fmt` is a signed data type"). Two CLASSes: three-register,
and `URa` with a 32-bit immediate in [63:32]. `IDEST_SIZE` 32, `ISRC_A_SIZE`/`ISRC_B_SIZE` 32,
`udp_pipe`, `INST_TYPE_COUPLED_MATH`.

The scalar twin `VIMNMX` documents the sense convention — `Pp@not = 1` (`!PT`) = MAX,
`Pp@not = 0` (`PT`) = MIN — and that ptxas emits `VIMNMX` rather than `IMNMX` on sm_90, with
U32/S32 encodings
([`../../sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Semantics, § IMNMX vs VIMNMX
comparison). `UVIMNMX` is the uniform mnemonic ptxas actually emits in descriptor range-policy
lowering: `UVIMNMX.S32 UR10, UR4, 0xc`, read there as `UR10 = max(log2(total)-7, 12)`
([`../../sm90/instr/ldg.md`](../../sm90/instr/ldg.md) § Semantics). That is the only ptxas
emission recorded in the repo and the printed form carries no predicate operand.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock
  timing boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090** — the probe spelling is `UVIMNMX.U8x4 URd, UR8, UR9, UPT`, the packed 4×8 form
  with both sources in the single row UR8--UR11 and the predicate destination disabled
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no `UVIMNMX` result is read back: min/max sense, the
  `PT`/`!PT` polarity, per-lane packed compare, `.RELU` and the immediate form are unverified for
  this mnemonic, and no `UVIMNMX` dependency distance is recorded (the only measured same-class
  UDP chain is `UIADD3`→`UIADD3` at minG 2,
  [`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).
