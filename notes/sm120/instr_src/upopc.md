## Semantics

**Uniform population count** — `POPC`'s uniform twin: `UPOPC URd, [~]URb|imm32` sets `URd` to
the number of set bits in the source.  The `[~]` modifier (bit [63] of the register CLASS)
counts the bits of `~URb` instead, and the immediate CLASS replaces that source with a 32-bit
immediate.  Both CLASSes are 32-bit with a single source: `0x12bf` (`URd, [~]URb`) and
`0x18bf` (`URd, imm32`).  The guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 12 cases pass, including the popcounts of `0`, `0xFFFFFFFF`
  and `0x0F0F0F0F`, the `[~]` inversion of the source, and the immediate form
  ([`sm90/instr/upopc.md`](../../sm90/instr/upopc.md) § Semantics,
  [`test_upopc.py`](../../../tests/asm_construct/test_upopc.py)).
- **RTX 5090 (GB202)** — pipe level: `UPOPC` sits in the logic/shift row of the 46-form
  coupled-UDP sweep, at 261 clocks for 256 independent operations (one instruction per clock
  per subcore) ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
