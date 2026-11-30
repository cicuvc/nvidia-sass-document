## Semantics

**Uniform virtual-count / pool operation:** `UVIRTCOUNT[.op][.pool] {URa | imm}` is the
uniform-datapath bookkeeping operation the `tcgen05` allocator executes when the owner warp
relinquishes allocation permission; the dump exposes `/op` and `/pool` slots, a `/one` alternate
class, and a uniform-register and an immediate form on two opcodes.  The observed spelling, and
the last allocator action of the 1-CTA TMEM path, is `UVIRTCOUNT.DEALLOC.SMPOOL 0x80`
([`sm100/instr/utcatomsws.md`](../../sm100/instr/utcatomsws.md) § Hand-assembled execution and
cubin ABI).

4 CLASS in the sm120 dump.  The type is `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` on `udp_pipe`
(`$VQ_UNORDERED`), `IDEST_SIZE` is 0 and `MIN_WAIT_NEEDED` is 1, with `src_rel_sb`/`dst_wr_sb`
both pinned `*7`; there is no data result, so only `req_bit_set` orders it, and the conditions are
CS-only plus a `URa` range check.

## Measured behaviour

- **B200 (sm_100a)** — the hand-assembled 1-CTA TMEM alloc/dealloc kernel containing
  `UVIRTCOUNT.DEALLOC.SMPOOL 0x80` ran to completion on a Modal B200 and returned the first
  allocation at TMEM column `0x0`; its bytes match the nvcc lowering of that path
  ([`sm100/instr/utcatomsws.md`](../../sm100/instr/utcatomsws.md) § Hand-assembled execution and
  cubin ABI).
- **B200 (sm_100a)** — relinquish does **not** clear the CBU `ATEXIT_PC`: two samples in one
  launch, one before and one after the elected lane executed `UVIRTCOUNT.DEALLOC.SMPOOL` plus the
  reserved-state store, were identical (`0x00002b6df75aa480`), so the at-exit PC stays armed.
- **B200 (sm_100a)** — scope is warp-group, not lane: with a global store after relinquish ptxas
  kept `UVIRTCOUNT.DEALLOC.SMPOOL` unconditional at warp-group scope and predicated only the
  reserved-state `STS.U8` on the elected-lane predicate.
- **No GB202 (sm_120) measurement** — nothing times or probes `UVIRTCOUNT` on sm_120 silicon, so
  its sm_120 behaviour is known only from the dump.
