## Semantics

**Uniform bitmask** — `BMSK`'s uniform twin: `UBMSK[.C|.W] URd, URa, URb|imm32` computes
`URd = ((1 << width) - 1) << pos`, truncated to 32 bits, with `URa` = position and `URb` =
width (the same role assignment as `BMSK`).  `CWMode` (field [75]) selects the overflow
behaviour: `C` (default) uses the operands as-is, so the "clamp" is only the natural 32-bit
truncation — `pos=2, w=32` gives `0xFFFFFFFC`, not a width-clamped `0x3FFFFFFC` — while `W`
takes `pos & 31` and `width & 31` before the same formula.

Two CLASSes: register width (`0x129b`, `URd, URa, URb`) and immediate width (`0x189b`,
`URd, URa, imm32`); the guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 17/17 cases pass: RIR (12) and RUR (5) forms, `C` and `W`,
  and boundary positions/widths, with the `C`-versus-`W` difference being exactly the
  truncation-versus-masking split above
  ([`sm90/instr/ubmsk.md`](../../sm90/instr/ubmsk.md) § Semantics,
  [`test_ubmsk.py`](../../../tests/asm_construct/test_ubmsk.py)).
- **RTX 5090 (GB202)** — pipe level: `UBMSK` is one of the logic/shift forms in the 46-form
  coupled-UDP sweep, at 261 clocks for 256 independent operations (one instruction per clock
  per subcore) ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
