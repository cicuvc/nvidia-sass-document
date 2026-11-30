## Semantics

**Uniform constant load:** `LDCU` is the sm_120 spelling of sm_90 `ULDC` — a `udp_pipe` load out of constant
memory into the uniform register file (`URd` = 8-bit field at [23:16])
([`ASSEMBLER_MANUAL.md`](../../../ASSEMBLER_MANUAL.md) § 8).  Its eight CLASSes are three *source* families ×
{scalar, `.256`} × {with, without an optional uniform predicate}: bound `c[Sa_bank:Sa][URa + Sa_offset]`
(`0x17ac`, `.256` = `0x1dac`), register-indexed bank `c[URa][URb + Sa_offset]` (`0x1bac`, `.256` = `0x15ac`),
and a VA form `[URa + Sa_offset]` (`0x19ac`, `.256` = `0x13ac`)
([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py)).  Scalar classes carry `sz` =
`SZ_U8_S8_U16_S16_32_64_128` (default `"32"`; `.128` = four-register 4-aligned quad) plus `texunpack`; `.256`
classes replace `sz` with `word_mask` at [83:80]+[35:32], whose popcount gives `IDEST_SIZE` (bits 0-3) and
`IDEST2_SIZE` (bits 4-7).

The dump types them `INST_TYPE_DECOUPLED_WR_SCBD` / `INST_TYPE_DECOUPLED_RD_WR_SCBD` with `MEM_SCBD = NONE`
and `VIRTUAL_QUEUE = $VQ_LDCU`; unlike most `udp_pipe` ops the write scoreboard is a real encoded field
(`dst_wr_sb <= VarLatOperandEnc`) ([`uldc.md`](../../sm90/instr/uldc.md) § Semantics), so a consumer waits it
with `req={n}` rather than a stall budget — the fixed-latency UDP throughput rules do not transfer.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — size semantics verified end to end: 32-bit, `.U8`/`.S8`/`.U16`/`.S16`
  zero/sign-extend into `URd`, `.64` fills the pair **low word first**, `.128` fills a four-register quad
  from two contiguous 8-byte params ([`uldc.md`](../../sm90/instr/uldc.md) § Semantics).
- **RTX 5090** — the wr claim is load-bearing: a `req`-less read can see `0x0`, a freshly loaded UR's first
  read returns the *old* value (a dummy `UMOV` settles it), and with the `req` missing the producer shows
  non-monotonic stale/fresh (`0x0` at gap 0, stale at gap 6, fresh ≥ 8 in one run)
  ([`pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) § LDCU-specific artifacts).
- **RTX 5090** — write side: `LDCU.128` completes a four-word, aligned destination row at the same observed
  11-clock scoreboard boundary as `LDCU.32`/`.64`, and an overlapping same-subcore `UMOV` write storm does
  not move it; where the decoupled completion merges with the fixed UDP write ports stays unresolved
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).
- **RTX 5090** — the bound form's `URa` is a **byte** offset (`URa=0` reads `0x55667788`, `URa=4` reads
  `0x11223344`, the halves of `0x1122334455667788`); `.256` `word_mask` is masked *compaction*, not a select:
  bit i picks 32-bit word i and the picked words pack into `URd` (bits 0-3) then `URd2` (bits 4-7), probed for
  masks `0x01` … `0xFF` ([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py)).
- **RTX 5090** — on the VA form `[!]UPp` is a **zero-fill enable, not a load guard**: an effective-true
  predicate zero-fills the destination, an effective-false one still loads, and the no-predicate ALT class
  always loads; the bindless `c[URa]` class needs a driver constant handle, so the probe only reports it
  ([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py) § D).
