## Semantics

**Uniform byte permute:** `URd = permute(URa, URb|imm32, URc)` — for each output byte `i`,
control nibble `i` of the second operand (LSB-first) selects a byte from the 8-byte concatenation
`{URc, URa}`: bits 1:0 give the byte index within the chosen source, bit 2 selects the source
(`0` = `URa`, `1` = `URc`), and bit 3 enables **sign-extension** of the selected byte (`0xFF` if
bit 7 of `byte[sel & 7]` is 1, else `0x00`, identical to [`PRMT`](../../sm90/instr/prmt.md)).
(An earlier note misread bit 3 as "forces `0x00` except `0xF → 0xFF`" because only byte 7 was
negative in the original test vector.)

2 CLASS: `0x1896` with the control as a 32-bit immediate at [63:32] and `0x1296` with it in
`URb`.  Fields: `URd` [23:16], `URa` [31:24], `URc` [71:64], and `idx` [72] — the `IDXOnly`
indexed-permute bit, 0 in every dumped form and ignored by GB202 hardware.  In the libcublas
corpus the control word is almost always `0x8880` with `URc = URZ` — byte 0 replicated with sign
extension into the upper three bytes ([`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) §
Verified encodings).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the nibble model above is silicon-verified for both immediate
  and `URb`-register control forms with an active second source `URc`: identity, interleave,
  cross-source byte picks (`a=0x03020100, b=0x7362, c=0x07060504 → 0x07030602`), and bit-3
  sign-extension across all 8 bytes (`a=0x83028100, c=0x87068504`: `b=0x89ab → 0x00ff00ff`,
  `b=0xba98 → 0xff00ff00`; [`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py),
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — setting `idx = 1` (bit [72]) in either the register (`0x1296`)
  or immediate (`0x1896`) form does **not** trap and produces the exact same output as `idx = 0`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — both control forms round-trip through the assembler before the launch
  (`UPRMT UR4, UR6, UR7, UR8` = `0x0000000706047296`, `UPRMT UR4, UR6, imm, UR8` =
  `0x1234567806047896`; [`tools/decode_uprmt.py`](../../../tools/decode_uprmt.py),
  [`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py)).
- **RTX 5090 (GB202, sm_120)** — `UPRMT` sits in the 46-form fixed-UDP sweep's logic/shift
  row (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`, `USGXT`, `UPRMT`): 256 independent operations
  take exactly 261 clocks, one operation per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
