## Semantics

**Uniform-datapath FP32 add:** `URd = URa + URc`.  Both sources are uniform registers, or
`URa` plus a 32-bit self-encoded immediate in [63:32]; the dumped attribute list gives the
`-`/`||` pair to each source (source A at [72]/[73], source C at [75]/[74]) and no modifier
to the destination.  Modifier fields: `ftz` [80] (noftz/FTZ), `rnd` [79:78] (`Round1`,
default RN), `sat` [77] (nosat).  `IDEST_SIZE` is 32, the only destination is a uniform
register, and the only pipe is `udp_pipe` (`INST_TYPE_COUPLED_MATH`).

`UFADD` has no sm_90 note and is absent from the sm_90 dump — the sm_90 uniform ALU has no
FP half ([`../index.md`](../index.md) § Blackwell-only instructions).  The half-precision
sibling `UFHADD` reuses the same opcode and differs in the attributes that carry the input
format ([81] = 1 plus [82] = `mode16` in the dumped `ufhadd__UUU` class), so the FP32 and
the F16/BF16 add are separate mnemonics over one opcode rather than two encodings apart.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UFADD` is one of the 46 coupled-UDP forms for which 256
  independent operations take exactly 261 clocks, i.e. `T(N) = N + 5`: one operation per
  clock after a five-clock timing boundary, with no slower initiation interval
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — with `yield=0` a single warp reaches 0.975 inst/clock on `UFADD` (listed
  together with `UFFMA`, `UFMUL`, `UIMNMX`); the shortfall is that same timing boundary, and
  the note explicitly attributes the half-rate lone-warp figure seen with `yield=1` to
  scheduler yield, not to the UDP pipe.
- **RTX 5090** — the probe spelling is `UFADD URd, UR8, UR9` with every source in the single
  row UR8--UR11, so the timed body isolates the add from operand collection; the read side
  spends one 128-bit URF row per clock per subcore, so distinct-row source placement, not the
  number of operands, is what costs throughput (same note § Uniform RF is organized as 20
  rows of four 32-bit words).
- **Not measured on the sm_120 part** — the arithmetic.  The probe uses "independent, dead
  UR destinations and never waits for their results"
  ([`probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py)), so no rounding, NaN,
  denormal or `.SAT` result of `UFADD` is verified on silicon and no dependent UFADD→UFADD
  latency is recorded anywhere in the repo.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `RN`/`RM`/`RP`/`RZ` rounding (`1.0 + 2^-24 → 0x3f800001` on `RP`), `.SAT` unit-interval `[0.0, 1.0]` clamping (`NaN → 0.0`, `-0.5 → 0.0`, `0.25 + 0.5 → 0.75`, `1.5 → 1.0`), and `.FTZ` subnormal flushing ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
