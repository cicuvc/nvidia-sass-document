## Semantics

**Move into a GPR.**  `Rd = Rb`, `Rd = imm32`, `Rd = URb`, and — through the indexed-RF classes — `Rd = R[URb]` /
`R[URd] = <source>`.  In `R[URx]` the uniform register holds the *number* of the GPR to touch, not the value being
moved, so both a dynamic read (`MOV Rd, R[URb]`) and a dynamic write (`MOV R[URd], Rb|imm|constant`) exist.  `wmsk`
(`PixMaskU04`, [75:72], default 15) is the 4-channel write mask carried by every variant.

The sm_120 dump has **10 CLASS**: the 32-bit `mov__RR`/`mov__RI`/`mov__RU` (`0x202`, `0x802`, `0x1c02`), the 64-bit
register-pair `mov_64__RR`/`mov_64__RU` (64-bit `IDEST_SIZE`/`ILABEL_Rb_SIZE` plus `MISALIGNED_REG_ERROR`), the
64-bit immediate `mov_imm64_` (`UImm(64)`), the three `indexedRF` shapes (`0x1478`, `0x1878`, `0x1c78`) and
`mov_nonconformity__RU` (`/SPILLONLY`, `spin` bit [88] driven by `nonconformity`).  Against the sm_90 set this drops
the const-bank `mov__RC`/`mov__RCx` and the constant-source `mov_indexedRF_IRFd__Cb`, and adds the 64-bit and
nonconformity shapes ([`sm90/instr/mov.md`](../../sm90/instr/mov.md) § Variant overview, § Key features).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — indexed-RF executes in both directions (`MOV R50, R[UR4]`, `MOV R[UR5], R16`,
  `MOV R[UR4], 0x76543210`), so the UR is a selector and not moved data ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Meaning and supported forms).
- **RTX 5090** — indexed costs nothing measurable: direct versus indexed MOV, read and write directions, take
  517/1029/2053/4101 clocks for 256/512/1024/2048 instructions in *both* cases, and NCU reports 2178 ALU
  instructions, zero uniform-pipe instructions, zero math/MIO/dispatch throttle and 602 `wait` for both
  2048-instruction runs ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § No additional visible execution resource).
- **RTX 5090** — the indexed selector is snapshotted at issue: after `UMOV UR4,44`, gaps 0–1 still select the old GPR
  group and gap 2 the new one, while a plain `IADD3` consuming UR4 sees the new value at gap 0; overwriting UR4 after
  the indexed MOV is issued never changes the GPR it touched, even at gap 0
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Selector sampling and forwarding).
- **RTX 5090** — dynamic leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog); as a producer, an ALU-Lite and
  an FMA-Lite consumer see the value at gap 2, an ALU-Heavy `IADD3` consumer at 3 fine / **4 safe coarse**, gap 1
  reads the old destination, and an underscheduled `MOV -> IADD3` can instead return launch/residue garbage
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `MOV.64` as an LDG address producer forwards at `minG=1` against a spec 6, and a `MOV R,UR` consumer
  sees a `UIADD3`-written UR at `minG=3` and a `UMOV`-written one at `minG=1`
  ([`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) § Updated sm120 forwarding taxonomy).
- **RTX 5090** — admission: register `MOV` is in the `IADD`/`MOV`/`SEL` class with only about **3** effective
  outstanding operations alone (curve `47,49,51,54,58,62,…`), not the 5-credit class of its immediate sibling
  `MOV32I` ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: the 64-bit `mov_64_*`/`mov_imm64_` shapes, `mov_nonconformity__RU`, and any
  sustained MOV issue-to-use recurrence.
- **RTX 5090 (GB202, sm_120)** — `MOV.64` verified for both GPR-pair and uniform-register-pair (`UR`) sources ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
