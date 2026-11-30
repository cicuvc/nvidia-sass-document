## Semantics

**Uniform-predicate-to-register move:** `UP2UR[.B0|.B1|.B2|.B3] URd, UPR[, URa, imm32|URb]`.
On silicon `UPR` is not one bit but the whole uniform-predicate file read as a bitmask (bit N =
uniform predicate UPN), so the simple form is `URd = mask`, `.Bx` inserts that mask into byte
lane x of `URd` (`<< 8*x`), and the imm/URb form adds the masked third operand:
`URd = URa + (mask & imm/URb)`.

Three CLASSes: the simple form and the immediate form share `0x1883` and are distinguished by
`URa=URZ` plus `Ra_offset=255`; the third takes a `URb` (`0x1c83`).  The `insert` (`op`) field
is [77:76]; the guard is `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the bitmask model is verified: predicate accumulation
  (`UP0`+`UP1` → 3), `VOTEU` writing the UPR file (`VOTEU.ANY UP2, PT` → 4), all four `.Bx`
  lanes, and the mask-AND addend model across every UPR/imm/URb combination
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics,
  [`test_up2ur.py`](../../../tests/asm_construct/test_up2ur.py)).
- **RTX 5090 (GB202)** — uniform predicates persist across launches exactly like the uniform
  register file, so a stale predicate bit makes UPR reads inconsistent unless the predicates
  are cleared first (the test uses an `UISETP.F` preamble over `UP0`..`UP3`)
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics).
- **RTX 5090 (GB202)** — pipe level: `UP2UR URd, UPR` is one of the uniform-predicate forms in
  the 46-form coupled-UDP sweep, at 261 clocks for 256 independent operations
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
