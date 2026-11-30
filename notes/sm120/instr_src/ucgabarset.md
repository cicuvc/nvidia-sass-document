## Semantics

`@UPg UCGABARSET URb` sets/initializes the thread-block-cluster (CGA) barrier from a
**uniform register** `URb` — the only family member that takes an input value.  One uniform
source, no GPR operand, no immediate and no target; the guard is the **uniform predicate**
`UPg` ([14:12], with the `@!UP` invert at [15]).  It is a `CGABAR_WRITERS` member and does
**not** block: it updates the barrier state, and subsequent `CGABAR_READERS` see a
**6-cycle** true dependency ([`ucgabar_set.md`](../../sm90/instr/ucgabar_set.md) § Latency).
The sm_120 dump gives `INST_TYPE_COUPLED_MATH`, `MIN_WAIT_NEEDED=0`, a 32-bit `ISRC_B_SIZE`,
and the extra `OOR_REG_ERROR` "Uniform register URb is out of range" beside
`Can only be used with CS` and the shared batch_t/usched_info condition.

Opcode **0x13c7**, `udp_pipe`.  `UCGABAR_SET` is **the same opcode and the same operation
under the other spelling** — the dump carries this one as the CLASS `ucgabarset_` and the
underscore form as the ALT CLASS `ucgabar_set_`; the sibling sm_120 note is
[`ucgabar_set.md`](ucgabar_set.md) and the sm_90 family note is
[`ucgabar_set.md`](../../sm90/instr/ucgabar_set.md).  It is not produced by the sampled
toolchain (cooperative-groups arrive/wait lower to `UCGABAR_ARV`/`_WAIT`), and nvdisasm does
not render the opcode — hand-patching gives raw bytes only — so the source-register
placement is dump-derived rather than observed in disassembly.

## Measured behaviour

- **No silicon measurement.** This opcode appears in no probe or test in the repo, and the
  family note records no host or probe line for it; its only evidence is the single
  field-level decoder vector (`UCGABAR_SET UR7`) in
  [`ucgabar_set.md`](../../sm90/instr/ucgabar_set.md) § Verified encodings.  The family's one
  hardware run is the ARV + WAIT pair in the 2-CTA cluster probe
  (`tests/asm_construct/test_ublkcp_multicast.py`), which does not execute SET.
- **No latency or throughput measurement**, and the `udp_pipe` numbers in
  [`udp_urf_topology.md`](../udp_urf_topology.md) do not transfer: that note measures coupled
  uniform scalar math and states the results must not be applied to
  "TMA commands and cluster/barrier control operations" merely because their static pipe name
  is also `udp_pipe`.
