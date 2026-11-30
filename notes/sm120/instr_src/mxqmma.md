## Semantics

**Block-scaled tensor-core MMA with the smaller (S2_6) element format.**  The sm_120 dump
gives `MXQMMA` one CLASS, `mxqmma_scale_`, on opcode `0x47e`, with the operand shape
`Rd, Ra, Rb, Rc, Re, Rh, URi` plus the `!UPp` uniform predicate: `Re` is the scale-A data,
`Rh` the scale-B data and `URi` the uniform selector, exactly the roles measured for
`QMMA.SF` ([`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § QMMA.SF —
block scaling).  Unlike `OMMA`, neither source takes a negate modifier, and there are no
row/col or 2:4-sparse CLASSes.  Sizes are fixed by the CLASS rather than by an operand
enum: `IDEST`/`ISRC_A`/`ISRC_C` = 128, `ISRC_B` = 64, `ISRC_E`/`ISRC_H`/`ISRC_I` = 32
([`../instr/mxqmma.md`](../instr/mxqmma.md)).

The `FORMAT` also lists `size`, `dstfmt`, `srcFmtA`, `srcFmtB` and `scalefmt` as optional
modifiers and pins `scaleVectorSz` to `1X`; the dump's legal-encoding table for this CLASS
declares only register range/alignment errors and the `batch_t`/`usched_info`/`reuse`
combination error — no srcFmt or size combination is rejected.  `URi` is the 8-bit field
[77:73]+[62:60] and `Rh` [59:52] carries its own reuse bit [51]
([`../instr/mxqmma.md`](../instr/mxqmma.md)).

Its role is fixed by the fp8/4-bit family: the note calls `MXQMMA.SF` (`0x47e`) the
smaller-format (**S2_6**) sibling of `QMMA.SF` (`0x47a`), and the decoder treats it as the
`QMMA.SF` shape at size `16832` with the `E4M3…E2M1` format enum and the `.E8` scale
format ([`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **No measurement of `MXQMMA` exists in the repo** — it appears only as a decoder target
  and as an exclusion entry in the scalar-pipe coverage gate
  ([`probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py)),
  so nothing below is a fact about this specific opcode.
- **RTX 5090** — the closest measured fact is the block-scaling behaviour of the
  `QMMA.SF` sibling on the same `.E8` scale operands: E8M0 `0x7F`/`0x80`/`0x7E` give
  1×/2×/0.5×, `Re`×`Rh` composes, and `URi`'s low 2 bits pick the `Re` byte (only `sel=0`
  was legal for `OMMA`, while `QMMA.SF` accepted `sel=0..3`)
  ([`test_qmma_sf.py`](../../../tests/asm_construct/test_qmma_sf.py),
  [`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § OMMA.SF).
- **RTX 5090** — pipe occupancy is likewise unmeasured for `MXQMMA`; the only tensor
  admission numbers on GB202 belong to the tested forms `HMMA.16816.F32.BF16` and
  `QMMA.16832.F32.E4M3.E4M3` (32 clocks/instruction) and `IMMA.16816.U8.U8`
  (16 clocks/instruction)
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission and
  subpipes).
- **RTX 5090 (GB202, sm_120)** — `MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X` executes on GB202 silicon (`S2_6` `1.0`, `E8` scale `1.0`, `K=32` → exact `32.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).
