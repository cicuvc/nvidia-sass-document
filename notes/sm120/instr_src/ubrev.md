## Semantics

**Uniform bit reverse** — `BREV`'s uniform twin: `URd = bit_reverse(URb)`, i.e. bit 0 becomes
bit 31 and bit 1 becomes bit 30.  Two CLASSes in the sm120 dump: register source (`0x12be`,
`URd, URb`) and immediate source (`0x18be`, `URd, imm32`, the 32-bit immediate occupying the
`Ra_offset` field at `[63:32]`).  There is no width or byte-select modifier; the guard is the
uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 9/9 cases pass: RUR (parameter input) and RIR (immediate
  `0x0F0F0F0F`) forms, bit 0 ↔ bit 31
  ([`sm90/instr/ubrev.md`](../../sm90/instr/ubrev.md) § Semantics,
  [`test_ubrev.py`](../../../tests/asm_construct/test_ubrev.py)).
- **RTX 5090 (GB202)** — the uniform-datapath recipe measured while verifying it: a UR freshly
  written by `LDCU` is not reliably readable by the first udp consumer of a kernel (it returns
  the previous launch's value) and needs a dummy udp read such as `UMOV` first; a GPR-pipe
  consumer of a udp-written UR needs an intervening udp instruction; and `LDCU` parameter
  reads lag ~4 launches when the CUBIN module is reused
  ([`sm90/instr/ubrev.md`](../../sm90/instr/ubrev.md) § SM120 verification notes).
- **RTX 5090 (GB202)** — pipe level: `UBREV` is one of the logic/shift forms in the 46-form
  coupled-UDP sweep, at 261 clocks for 256 independent operations
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
