## Semantics

`@UPg UCGABARGET URd` reads the thread-block-cluster (CGA) barrier's current token/phase out
of the on-chip `CGABARRIER` resource into a **uniform register** `URd`.  One uniform
destination, no GPR operand, no immediate and no target; the guard is the **uniform
predicate** `UPg` ([14:12], with the `@!UP` invert at [15]).  It is a `CGABAR_READERS` member
and does **not** block — it samples the state, so a reader following `UCGABARARV`/`UCGABARSET`
is modelled with a **6-cycle** true dependency
([`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md) § Latency).  The sm_120 dump gives
`INST_TYPE_COUPLED_MATH`, `MIN_WAIT_NEEDED=0`, a 32-bit `IDEST_SIZE`, and a third
legal-encoding condition the other family members do not have — `OOR_REG_ERROR` "Uniform
register URd is out of range" — beside `Can only be used with CS` and the shared
batch_t/usched_info condition.

Opcode **0x15c7**, `udp_pipe`.  `UCGABARGET` is **the same opcode and the same operation
under a second spelling** — the sm_120 dump carries this one as the ALT CLASS `ucgabarget_`;
the sibling sm_120 note is [`ucgabar_get.md`](ucgabar_get.md) and the sm_90 family note is
[`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md).  Neither spelling is produced by the
sampled toolchain (cooperative-groups arrive/wait lower to `UCGABAR_ARV`/`_WAIT`) and
nvdisasm does not render the opcode — hand-patching gives raw bytes only — so the
uniform-destination placement is dump-derived rather than observed in disassembly.

## Measured behaviour

- **No silicon measurement.** This opcode appears in no probe or test in the repo, and the
  family note records no host or probe line for it; its only evidence is the single
  field-level decoder vector (`UCGABAR_GET UR5`) in
  [`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md) § Verified encodings.  The family's one
  hardware run is the ARV + WAIT pair in the 2-CTA cluster probe
  (`tests/asm_construct/test_ublkcp_multicast.py`), which does not execute GET.
- **No latency or throughput measurement**, and the `udp_pipe` numbers in
  [`udp_urf_topology.md`](../udp_urf_topology.md) do not transfer: that note measures coupled
  uniform scalar math and states the results must not be applied to
  "TMA commands and cluster/barrier control operations" merely because their static pipe name
  is also `udp_pipe`.
