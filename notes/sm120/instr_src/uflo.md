## Semantics

**Uniform find-leading-bit boundary:** `URd = boundary(URb)`, scanning from bit 31 down for the
first bit that **differs from bit 31** — not a plain leading-one count.  `bit31 = 0` gives the
highest set bit; `bit31 = 1` gives the highest *cleared* bit below the leading run of ones; an
all-equal input (`0` or `0xFFFFFFFF`) gives `0xFFFFFFFF` (no boundary).  Modifiers: `[~]` on the
source inverts it first, and `.SH` reports `31 - boundary`, i.e. the length of the leading run.
The result also lands in the uniform predicate pair `UPu`.  Two CLASSes: register (`0x12bd`,
`URb`) and 32-bit immediate (`0x18bd`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the boundary reading is what the hardware implements, verified
  against every single-bit input, leading one/zero runs and the two sentinels: `0xC0000000 → 29`,
  `0xFFFF0000 → 15`, `0x80000000 → 30`, all-equal → `0xFFFFFFFF`; `.SH` gives `0xFFFF0000 → 16`
  (= the leading run length), `[~]` inverts the input before the scan, and both the register and
  the immediate opcode behave the same
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Semantics, verified with
  `../../../tests/asm_construct/test_uflo.py`).
- **RTX 5090** — the same run verified the uniform predicate pair output (`UPu`) for the
  boundary value; no ptxas or libcublas emission of `UFLO` was found in the sm_90 captures, so
  the instruction is only reachable through hand-built SASS
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Semantics).
- **Static latency table (not measured)** — `UFLO` belongs to the `UDP_subset` group: output
  1–7 cycles, true dependency 4–12 cycles
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Latency).  The uniform datapath itself
  measures one fixed scalar UDP instruction per clock per subcore with no UDP forwarding
  ([`../udp_urf_topology.md`](../udp_urf_topology.md)).
