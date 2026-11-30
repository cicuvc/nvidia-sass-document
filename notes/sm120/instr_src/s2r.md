## Semantics

**Read special register into a GPR:** `S2R Rd, SRa` copies the hardware special register
selected by the 8-bit `SRa` index [79:72] into the 32-bit `Rd` [23:16] (`Rd` ≠ R254 and
≤ MAX_REG−1).  Opcode `0x919`, `mio_pipe`, `$VQ_UNORDERED`,
`INST_TYPE_DECOUPLED_RD_WR_SCBD`: the read is **variable-latency** and signals completion
through a write scoreboard (`dst_wr_sb`/`src_rel_sb` are real `VarLatOperandEnc` fields), so a
consumer must wait the claimed barrier rather than rely on stall cycles.

The index map is the useful half of the instruction: 0 `SR_LANEID`, 33/34/35 `SR_TID.X/Y/Z`,
37/38/39 `SR_CTAID.X/Y/Z` (note the gap at 36), 56–60 the `SR_EQ/LT/LE/GT/GEMASK` lanemasks,
67 `SR_VIRTUALSMID`, 52–55 `SR_LWINLO/SWINSZ/LMEMLOSZ/LMEMHIOFF`, 136 `SR_CgaCtaId`.  Indices
84/85 (`SR_ESR_PC`/`_HI`) are trap-mode only and raise an error in user mode.  Not every SR
read is S2R: `clock()`/`clock64()` use the coupled `CS2R` (0x805) on `SR_CLOCKLO/HI`
([`sm90/instr/s2r.md`](../../sm90/instr/s2r.md) § Semantics, § SpecialRegister index map).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — without the scoreboard wait the S2R result is garbage and a
  store address computed from it faulted (700): ptxas emits `S2R R7, SR_TID.X &wr=0x0` and the
  **first consumer** waits `&req={0}`.  The working hand-built sequence is
  `S2R R2, SR_TID.X;[0:7:{}:5:1]` followed by `IADD3 R5, R2, R2, RZ;[7:7:{0}:5:1]`; after the
  fix per-thread `SR_TID.X` reads 0..7 correctly, and the wait belongs on the first consumer,
  not on the eventual store ([`../encoding-addressing.md`](../encoding-addressing.md) § 11. S2R
  special-register reads need a write scoreboard).
- **RTX 5090 (GB202, sm_120)** — the same scoreboard rule is what `tests/asm_construct/test_s2r.py`
  demonstrates end-to-end: claiming `wr=SB0` on the S2R and waiting `req={0}` in the consumer
  makes per-lane thread-id addressing in hand-built ELFs work
  ([`../../../tests/asm_construct/test_s2r.py`](../../../tests/asm_construct/test_s2r.py)).
- **GB20x (sm_120)** — a fragment S2R patch found no address-like special register: candidate
  direct-CBE address (21/22), circular-queue address (98/99) and invocation/TTU metadata
  (29/133) all read zero, while the positive control reading `SR_LANEID`/`SR_TID.X` produced
  nonzero per-lane values ([`sm75/instr/s2r.md`](../../sm75/instr/s2r.md) § Graphics-observed
  semantics).
- **Not measured** — there is no per-SR latency or throughput table on any part; the
  write-scoreboard rule above is the only published timing constraint, and out-of-range or
  unnamed SR indices remain untested
  ([`sm90/instr/s2r.md`](../../sm90/instr/s2r.md) § Open questions).
