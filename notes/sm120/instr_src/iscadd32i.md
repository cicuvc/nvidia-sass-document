## Semantics

**Scaled add with an immediate addend:** `Rd = (Ra << scaleU5) + Sb`, where `Sb` is a 32-bit
signed immediate in the `Ra_offset` field [63:32] and `scaleU5` sits at [79:75]; only `Ra` is
scaled and it takes a `-` negate.  The third operand slot is the predicate `Pu`, which the
sm_120 probe always passes as `PT`, so its carry meaning is unmeasured here.  Functionally this
is the immediate twin of `ISCADD` (`ISCADD` takes `Rb` in that slot).

The dump shape is identical in the sm_90 and sm_120 dumps — one CLASS, immediate only (`RIR`) —
so the sm_90-side encoding discussion applies unchanged; there is no `.X` carry-chain variant
and no const-bank form (*sm_90 ↔ sm_120* below).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — dynamic leaf is **ALU Heavy**: 128 instances increment
  `smsp__inst_executed_pipe_aluheavy`, the same leaf as `ISCADD` and `IADD3`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — `ISCADD32I` is in the normal ALU-Heavy crossing class: 3 fine / **4 safe
  coarse** to an ALU-Lite consumer and to an FMA-Lite `FADD`, while a same-leaf `IADD3`
  consumer sees it at **gap 2** ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result
  matrix).
- **RTX 5090** — the probe case pins the arithmetic: `R24 = 0x0fe00000`, `Sb = 0x1`, scale
  `0x2` is treated as finished only at `0x3F800001`, i.e. `(Ra << scale) + Sb`
  ([`../../../tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py)).
- **Not measured on the sm_120 part**: no sustained issue-to-use chain, no admission-depth or
  same-subcore-conflict entry of its own — the ALU-Heavy sweeps name `IADD3` as the
  representative and leave the other Heavy result sub-classes to do
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 下一步).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `(Ra << N) + imm32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
