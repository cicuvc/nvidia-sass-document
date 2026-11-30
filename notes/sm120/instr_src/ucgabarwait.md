## Semantics

`@UPg UCGABARWAIT` blocks until the thread-block-cluster (CGA) barrier's arrival condition
is satisfied — the rendezvous half of the pair begun by [`ucgabararv.md`](ucgabararv.md)
(`UCGABARARV`).  No register operands (every `ISRC_*`/`IDEST_*` is 0), no immediate and no
target: the only operand field is the **uniform predicate** guard `UPg` ([14:12], with the
`@!UP` invert at [15]).  It is a `CGABAR_READERS` member — it samples the barrier and does
not update it.  Compute-only: the legal-encoding condition is `Can only be used with CS`.

Opcode **0x1dc7**, `udp_pipe`; the sm_120 dump gives `INST_TYPE_COUPLED_MATH` with
`MIN_WAIT_NEEDED=0`, i.e. no data scoreboard, unlike `UCGABARARV`.  On the sm_90 dump it is
one of four `COUPLED_MATH` outliers that still carry a `VIRTUAL_QUEUE` (`VQ_UNORDERED`) "for
synchronization semantics without variable latency"
([`scoreboards.md`](../../sm90/arch/scoreboards.md) § Virtual Queue vs Pipe — the sm_120
extractor does not carry `VIRTUAL_QUEUE`).  A writer→reader true dependency from
`UCGABAR_ARV`/`UCGABAR_SET` is modelled at **6 cycles**
([`ucgabar_arv.md`](../../sm90/instr/ucgabar_arv.md) § Latency — the CGABARRIER resource).

`UCGABARWAIT` is **the same opcode and the same operation under a second spelling** — the
sm_120 dump carries this one as the ALT CLASS `ucgabarwait_`, and its note is
[`ucgabar_wait.md`](ucgabar_wait.md).  `cluster_group::barrier_wait(token)` lowers to this
opcode, so arrive/wait is the CGA-barrier-specific piece of a cluster `.sync()`, which also
emits `BAR.*`/`MEMBAR`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the `UCGABAR_WAIT;` that follows `UCGABAR_ARV;` in the
  repo's 2-CTA cluster probe (grid 2 × block 32, `#pragma CLUSTER(2,1,1)`) is executed and
  the kernel proceeds past it: the launch completes without fault or hang, and the guarded
  bulk copy's mbarrier phase then completes with the copied data correct
  ([`ublkcp.md`](../../sm90/instr/ublkcp.md) § Multicast / cluster → Cluster sync; probe
  [`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)).
  The probe writes the underscore spelling, so it fixes the operation, not which of the two
  dumped mnemonics nvdisasm would print.
- **No timing measured** — [`../MEASUREMENTS.md`](../MEASUREMENTS.md) lists this mnemonic with
  no measurement, and the family note records no probe line, so the `6 cycles` above is the
  dump's resource model, not a measured number.  The probe brackets the wait
  `[7:7:{}:5:1]` (no scoreboard claim, stall 5); nothing was timed.
