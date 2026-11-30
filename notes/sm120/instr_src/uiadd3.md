## Semantics

**Uniform three-input integer add:** `URd = URa + URb + URc (mod 2^32)`, with `[-]` negating
an individual source.  `UPu` captures the carry of the first stage `(URa + URb) >= 2^32` and
`UPv` the carry of the second stage `((URa + URb) mod 2^32) + URc >= 2^32`.  The `.X` overlay
adds explicit carry-ins instead: `sum += UPp + UPq`, each set predicate contributing 1, with
`[!]` negating the input bit and `[~]` (not `[-]`) inverting a source.  Negating both `URa` and
`URb` is an illegal encoding — the dump rejects it as "nA-URb"/"URa-nB", and the `.X` invert
pair as "invA-URb"/"Ra-invB".

Four CLASSes, all 32-bit, over `0x1290` (register middle source) and `0x1890` (immediate
middle source), each with and without `.X`.  There is no constant-bank operand class on the
uniform path, and the 64-bit width is the separate `UIADD3.64`, not a suffix of these classes.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 16 cases pass, including three-input overflow
  (`0xFFFFFFFF*3` produces carries 1 and 1), negated sources, the immediate form and the `.X`
  carry chain ([`sm90/instr/uiadd3.md`](../../sm90/instr/uiadd3.md) § Pu and Pv,
  [`test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py)).
- **RTX 5090 (GB202)** — pipe level: `UIADD3` and `UIADD3.X` are in the integer/address row of
  the 46-form sweep, at 261 clocks for 256 independent operations, and `UIADD3` measures
  0.975 inst/clock in the single-warp throughput table
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202)** — `UIADD3` is also the phase-aligned write-visibility probe that bound
  fixed UDP commit at two independently addressed 32-bit write services per clock
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).
