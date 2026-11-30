## Semantics

**Uniform move:** `URd = URb` (`0x1c82`) or `URd = imm32` (`0x882`) — pure uniform data
movement with no arithmetic.  The sm120 dump adds 64-bit forms, `UMOV.64 {URd,URd+1} =
{URb,URb+1}` or `= imm64`, for four CLASSes in total (register, imm32, 64-bit register,
64-bit immediate); the sm_90 dump has only the two 32-bit ones.  The `size` field sits at
[80], and the 64-bit CLASSes require aligned `URd`/source pairs (`MISALIGNED_REG_ERROR`).
The guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the register and imm32 forms (opcodes `0x1c82`/`0x882`), the
  `.64` pair and the 64-bit immediate form all encode and execute
  ([`sm90/instr/umov.md`](../../sm90/instr/umov.md) § Semantics,
  [`test_umov.py`](../../../tests/asm_construct/test_umov.py)).
- **RTX 5090 (GB202)** — UMOV is the standard udp "settling" filler of the uniform tests: a
  dummy `UMOV` first read closes the gap between a `LDCU`-loaded UR and its first real
  consumer, and another sits between a udp producer and a GPR-pipe consumer
  ([`sm90/instr/umov.md`](../../sm90/instr/umov.md) § Semantics).
- **RTX 5090 (GB202)** — scalar `UMOV` and 64-bit `UMOV.64` each sustain one instruction per
  clock (0.975 inst/clock in the throughput table), so fixed UDP commit accepts at least two
  adjacent 32-bit words per clock
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).
- **RTX 5090 (GB202)** — an `UMOV UR4,44` producer followed by indexed MOV/HMMA shows the
  selector boundary at gaps 0--1 (old GPR group) versus gap 2 onward (new group), while an
  ordinary `IADD3` consuming `UR4` as data already sees the new value at gap 0 — a UDP-to-ALU
  forwarding path the indexed selector does not use
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Selector sampling and forwarding).
