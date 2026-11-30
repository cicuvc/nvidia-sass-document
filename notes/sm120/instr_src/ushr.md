## Semantics

**Uniform shift right** — `SHR`'s uniform twin: `USHR[.C|.W][.S32|.U32] URd, URa, URb|imm`.
The dump's `fmt` field ([74:73]) picks arithmetic (`S32`, sign-fill) or logical (`U32`)
shifting, and only those two values are legal — any other encoding raises
`ILLEGAL_INSTR_ENCODING_ERROR` ("Invalid fmt field value").  `cw` at [75] selects clamp (`C`,
default) or wrap (`W`) of the count; the guard is `UPg` at [14:12]/[15].

Two CLASSes exist: register count (`0x1299`, `URd, URa, URb`) and immediate count (`0x1899`,
`URd, URa, imm32`).  Unlike `USHL` there is no third class taking its value source from an
immediate field.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing mnemonic-specific is measured: no functional test or
  edge-case sweep for `USHR` exists, and its sm_90-side note is dump-derived only
  ([`sm90/instr/ushr.md`](../../sm90/instr/ushr.md)).
- **RTX 5090 (GB202)** — pipe level only: `USHR.U32 URd, UR8, UR9` is one of the 46 coupled
  forms in the sweep, where 256 independent operations take exactly 261 clocks (one uniform
  instruction per clock per subcore)
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput,
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.S32` arithmetic vs `.U32` logical right shift, `.C` clamp-at-32 vs `.W` wrap-mod-32 ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
