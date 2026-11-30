## Semantics

**Uniform shift left** — `SHL`'s uniform twin: `USHL[.C|.W] URd, URa, URb|imm` shifts `URa`
left by the count held in `URb` or in an immediate.  `CWMode` (field [75]) selects clamp
(`C`, the default) or wrap (`W`) of the count; the guard is the uniform predicate `UPg` at
[14:12]/[15].  Three CLASSes in the sm120 dump: register count (`0x1299`, `URd, URa, URb`),
immediate count (`0x1899`, `URd, URa, imm32`), and a third whose A source is the immediate
`Sa` field with a register count (`0x1499`) — the uniform datapath has no constant-bank
operand class.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing mnemonic-specific is measured: `USHL` has no
  functional test and no edge-case sweep in the repo, and its sm_90-side note is dump-derived
  only ([`sm90/instr/ushl.md`](../../sm90/instr/ushl.md)).
- **RTX 5090 (GB202)** — pipe level only: `USHL URd, UR8, UR9` is one of the 46 coupled forms
  in the exhaustive sweep, and every representative takes exactly 261 clocks for 256
  independent operations, i.e. one uniform instruction per clock per subcore
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput,
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.C` (default) clamps shift amount at 32 (`→ 0`) and `.W` wraps modulo 32 ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
