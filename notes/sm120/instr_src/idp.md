## Semantics

**Integer dot product with accumulate:** `Rd = Rc + Σ_i f(A_i)·f(B_i)` over packed sub-word
elements.  `.4A` multiplies four byte pairs; `.2A.LO`/`.2A.HI` read `Ra` as two 16-bit
elements and `Rb` as four 8-bit elements, taking `b[0:1]` for `.LO` and `b[2:3]` for `.HI` —
PTX `dp4a`/`dp2a` in one fixed-latency instruction.

The sm_120 dump carries four CLASSes — `idp_2a__R`, `idp_2a__URb`, `idp_4a__R`,
`idp_4a__URb` — on one opcode pair: `0x226` with a register B operand, `0x1c26` with a
uniform one.  The `mode` field [77:76] selects 4A (0), 2A.LO (1) or 2A.HI (3); `SrcAFmt` [73]
is U8/S8 in 4A mode and U16/S16 in 2A mode, `SrcBFmt` [74] is always U8/S8, and [75] negates
the accumulator (`-Rc`, i.e. two's-complement negation of the addend).  `.reuse` exists on
`Ra`/`Rb`/`Rc` and is illegal together with the `?DRAIN`/`?WAITn_END_GROUP` scheduling
tokens, as the dump's condition rows state.  The const-bank forms of the sm_90 dump
(`0xa26`, `0x1a26`, documented there under `IDP4A`) are absent here
([`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the semantics are PTX `dp4a`/`dp2a`: measured in a
  hand-built ELF against Python references, with all four 4A format combinations, the `-Rc`
  accumulator negation and three 2A combinations passing
  (`A4 = 0x01234567`, `B4 = 0x81828384`, `c = 5`)
  ([`test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py)).
- **RTX 5090** — the same test's offline check byte-matches ptxas sm_120 output for all seven
  dot-product variants it assembles (`0x00000009000b7226` for `IDP.4A.U8.U8`), so the
  encodings above are the compiler's own.
- **RTX 5090** — both 2A modes accumulate `Rc`: `.LO` and `.HI` were verified with `c = 1`,
  so the `.HI` result is not an expansion-only value.
- **RTX 5090** — result readiness is the ordinary FMA-Heavy LO boundary: gap 2 to ALU Lite,
  FMA Lite and FMA Heavy, ALU Heavy 3 fine / 4 coarse, and at gap 2 ALU Heavy reads exactly
  `Ra` (`0x01010101` for `IDP.4A`, `0x00010001` for `IDP.2A`) — an early `Ra` bypass, not a
  dot-product intermediate ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit
  result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, with no activity on
  ALU Heavy, ALU Lite or FMA Lite
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Heavy subpipe of
  physical Shared FMA Heavy); the family admission figure for `IDP` is about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **Not measured**: a throughput curve for `IDP` on its own (only the family figure above),
  the uniform-B CLASSes, and `.reuse` interaction with the scheduling tokens.
