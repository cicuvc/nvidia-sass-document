## Semantics

**Uniform-register-to-uniform-predicate move** — the reverse direction of `UP2UR`.  The
operand list is `UPR :URa <B3B0 selector> :URb|imm32`: there is no register destination at
all, and the dump reflects that with a non-existent destination operand map and
`IDEST_SIZE 0`, so the state written is the uniform predicate file rather than a UR.
`ur2up_selA` (field [77:76]) is the byte/predicate selector.

Two CLASSes: immediate (`0x1884`) and `URb` second source (`0x1c84`), both reading `URa` in the
`Sa` field with the immediate at `[63:32]`.  The guard is the uniform predicate `UPg` at
[14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing mnemonic-specific is measured: no functional test,
  probe OPS entry or silicon observation records what `UR2UP` writes, and its sm_90-side note
  is dump-derived only ([`sm90/instr/ur2up.md`](../../sm90/instr/ur2up.md)).
- **RTX 5090 (GB202)** — the pipe-level fact that applies: one fully pipelined scalar UDP lane
  per subcore admits one instruction per clock after uniform-RF collection, and the paired
  instruction `UP2UR` — which drives the same `UPR` file from the other direction — measures
  inside that class ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
