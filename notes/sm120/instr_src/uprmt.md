## Semantics

**Uniform byte permute:** `URd = permute(URa, URb|imm32, URc)` — for each output byte `i`,
control nibble `i` of the third operand (LSB-first) selects a byte: bits 1:0 give the byte
index within the chosen source, bit 2 the source (`0` = `URa`, `1` = `URc`), and bit 3
forces `0x00` except for selector `0xF`, which gives `0xFF`
([`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) § Semantics,
[`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py) header).  It is the uniform
twin of [`PRMT`](../../sm90/instr/prmt.md).

2 CLASS: `0x1896` with the control as a 32-bit immediate at [63:32] and `0x1296` with it in
`URb`.  Fields: `URd` [23:16], `URa` [31:24], `URc` [71:64], and `idx` [72] — the `IDXOnly`
indexed-permute bit, 0 in every dumped form.  A third of the byte-select space is the
zero/ones generator, not a second-source read.  In the libcublas corpus the control word is
almost always `0x8880` with `URc = URZ` — every byte selecting byte 0 of the first source,
i.e. a byte replicate ([`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) § Verified
encodings).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the nibble model above is silicon-verified: identity
  control `0x76543210`, interleave `0x5410`, byte splats, invalid selectors (bit 3 set,
  except `0xF`) → `0x00`, `0xF` → `0xFF`, with both the register and the immediate control
  form ([`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py) header,
  [`sm90/instr/uprmt.md`](../../sm90/instr/uprmt.md) § Semantics).
- **RTX 5090** — both control forms round-trip through the assembler before the launch
  (`UPRMT UR4, UR6, UR7, UR8` = `0x0000000706047296`, `UPRMT UR4, UR6, imm, UR8` =
  `0x1234567806047896`; [`tools/decode_uprmt.py`](../../../tools/decode_uprmt.py),
  [`test_uprmt.py`](../../../tests/asm_construct/test_uprmt.py)).
- **RTX 5090 (GB202, sm_120)** — `UPRMT` sits in the 46-form fixed-UDP sweep's logic/shift
  row (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`, `USGXT`, `UPRMT`): 256 independent operations
  take exactly 261 clocks, one operation per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Not measured**: what `idx` = 1 (indexed permute) changes, and the `URb`-control form
  under an active second source — `URc` is `URZ` in every dumped vector.
