## Semantics

**Uniform-datapath packed integer add:** `URd = URa + URb` on sub-word lanes, with one optional
negate. `fmt` (slot `sz`, [75:73]) is `FMT_viadd` with six legal values — U32, U16x2, S32, S16x2,
U8x4, S8x4 — so one opcode covers a scalar add and a 2×16 or 4×8 per-lane add; `isat` (bit [80])
is noisat/ISAT, `URa@negate` sits at [72] and `URb@negate` at [63], and the dump rejects both at
once (`nA-URb`, `Ra-nURb`). Two CLASSes: three-register, and `[-]URa` with a 32-bit immediate
second addend in [63:32]. `IDEST_SIZE` 32, both sources 32-bit, `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `VIADD` uses the same
`fmt` field with the same six `FMT_viadd` values, and its silicon-verified behaviour on RTX 5090
(14-case battery) is: one negate at most; `.ISAT` saturates per lane (S32 at the 32-bit limits,
S16x2 per half-word); packed forms wrap lane-wise without `.ISAT`
([`../../sm90/instr/viadd.md`](../../sm90/instr/viadd.md) § SM120 verification). The uniform
form's lane behaviour was not measured.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UVIADD.U8x4 URd, UR8, UR9`, the packed 4×8 form with both
  sources in the single row UR8--UR11; the packed formats cost no more than the scalar ones in
  that sweep, which the note reads as "no tested internal function has an initiation interval
  above one clock" ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no summed or saturated lane value of `UVIADD` is read
  back: per-lane wrap, `.ISAT`, the `[-]` negates and the six formats are unverified for this
  mnemonic, and no `UVIADD` dependency distance is recorded (the only measured same-class UDP
  chain is `UIADD3`→`UIADD3` at minG 2,
  [`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).
