## Semantics

**Three-input integer add:** `Rd = (±Ra) + (±Rb) + (±Rc)`.  `Pu` is the carry of `Ra+Rb` (bit
32 of the 33-bit intermediate sum), `Pv` the carry of the three-way total, so `Pu+Pv ∈ {0,1,2}`;
`Ra` and `Rb` may not be negated together (`nA-Rb` / `Ra-nB`) while `Rc`'s negate is independent.
The `.X` CLASS switches all three sources to ones-complement `[~]` and makes the same slots a
carry chain, `Rd = Ra + Sb + Rc + Pu_in + Pv_in`, with the new carries in `Pp`/`Pq`
([`sm90/instr/iadd3.md`](../../sm90/instr/iadd3.md) § Variant overview, § Carry semantics).

The sm_120 dump keeps 6 CLASS — immediate, register and uniform-register, each plain and `.X` —
and drops the sm_90 const-bank shapes (`RCR`, `RCxR`); it is 32-bit only with no HI/WIDE form,
defaults both carries to `PT`, and fixes `dst_wr_sb`/`src_rel_sb` (no scoreboard barrier).

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 12.8)** — hand-assembled battery: `5+3+1 = 9`, `Rc=RZ` gives
  `8`, negated `Rc` gives `0xFFFFFFFD`, three `0x80000000` give `Rd=0x80000000, Pu+Pv=1`, three
  `0xFFFFFFFF` give `Rd=0xFFFFFFFD, Pu+Pv=2`, and the `.X` chain turns `0xFFFFFFFF+1` into carry
  `1` ([`sm90/instr/iadd3.md`](../../sm90/instr/iadd3.md) § SM120 empirical verification).
- **RTX 5090** — dynamic leaf is **ALU Heavy** (`smsp__inst_executed_pipe_aluheavy`); every
  GPR-producing ALU-Heavy instruction reaches an `IADD3` consumer at **gap 2** (fine and coarse;
  gap 1 stale), and the carry `Pu` reaches the ALU-Heavy `P2R` path at **2** but an ALU-Lite
  selector at 3 fine / **4 coarse** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).
- **RTX 5090** — sustained issue-to-use is nominal gap 4, ≈4.04 clocks, after silently wrong
  schedules at gap 2/3 ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md)
  § 普通 fixed scalar 结果).
- **RTX 5090** — same-subcore self-pressure `E_dispatch +1.646`, `E_execute +0.309`,
  `E_total +1.955` victim cycles/instruction; an `IADD3` victim under an `FFMA` contender scores
  `+1.690` ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Preliminary
  naked-run matrix).
- **RTX 5090** — admission floor: 2E+1O `IADD3` runs 2.00 clocks/instruction and still 2.00
  after reusing one even source (≈0.5 inst/clock that is not RF collection), and
  `IADD3 Rd, R24, RZ, RZ` with a same-subcore second stream raises the victim from 2.02 to
  ≈3.54--4.0 while a different-subcore stream leaves it near 2
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Single-warp reuse
  discriminator); the homogeneous effective depth is about **12** operations per subcore
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: `.reuse`-bearing two-warp throughput (reuse schedules
  need `yield=0` and skew scheduler fairness).
