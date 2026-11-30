## Semantics

`@UPg UCGABARARV[.SYNCALL]` is the thread-block-cluster (CGA) barrier **arrive**: the
participant posts its arrival on the on-chip `CGABARRIER` resource, updating the arrival
count.  It is a **uniform** op (one action per uniform datapath, guarded by a **uniform
predicate** `UPg`, [14:12] plus the `@!UP` invert at [15]), takes **no register operands**
(every `ISRC_*`/`IDEST_*` is 0) and does **not** block — the blocking half of the rendezvous
is the matching [`ucgabarwait.md`](ucgabarwait.md).  Bit [72] is `syncall` → `.SYNCALL`, the
all-participant variant, dump-documented (it did not render under cubin-patch); compute-only,
legal-encoding condition `Can only be used with CS`.

Opcode **0x19c7**, `udp_pipe`, `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`,
`MIN_WAIT_NEEDED=1`.  `UCGABAR_ARV` is **the same opcode and operation under a second
spelling** (this one is the ALT CLASS `ucgabararrive_`; the other is `ucgabar_arrive_`,
[`ucgabar_arv.md`](ucgabar_arv.md)); the family note is
[`ucgabar_arv.md`](../../sm90/instr/ucgabar_arv.md).  ARV is both a `CGABAR_WRITERS` and a
`CGABAR_READERS` member, so writer→reader is modelled at **6 cycles**; the sm_90 tables also
list `EXIT` as a `CGABAR_READERS` member (a thread cannot retire with CGA-barrier
participation outstanding), the sm_120 set only the barrier mnemonics
([`sm120_latencies.txt`](../../../sm120_latencies.txt)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the repo's only silicon exercise of the family: a
  hand-assembled `UCGABAR_ARV;` then `UCGABAR_WAIT;` in a 2-CTA cluster kernel
  (`#pragma CLUSTER(2,1,1)`, grid 2 × block 32) guarding a cluster bulk copy executes and the
  launch completes without fault or hang, the downstream mbarrier phase completing with the
  copied data correct ([`ublkcp.md`](../../sm90/instr/ublkcp.md) § Multicast / cluster → Cluster sync; probe [`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)).
  The probe writes the underscore spelling, so it fixes the operation, not which of the two dumped mnemonics a disassembler would print.
- **No latency or throughput measurement** — the family note records no probe line, so the `6 cycles` above is the dump's `CGABARRIER` resource model, not a measured number; the probe issues the pair at stall 5 with no scoreboard claim, and nothing was timed.
