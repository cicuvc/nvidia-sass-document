## Semantics

**Four-element integer dot product with accumulate:** `Rd = Rc + Σ_{i=0..3} f(a.b[i])·f(b.b[i])`,
the four bytes of `Ra` and `Rb` multiplied pairwise and summed into a 32-bit result, i.e. PTX
`dp4a`.  `SrcAFmt` [73] selects U8/S8 for the A bytes, `SrcBFmt` [74] U8/S8 for the B bytes,
and [75] negates the accumulator (`-Rc`, two's complement).  `.reuse` is offered on
`Ra`/`Rb`/`Rc` and is illegal with the `?DRAIN`/`?WAITn_END_GROUP` scheduling tokens.

`IDP4A` is the 4A-only spelling: the dump fixes the mode field [77:76] to 0 and exposes no
`mode` token, so only the two format suffixes and `-Rc` vary.  On sm_120 it has two CLASSes,
register B (`0x226`) and uniform B (`0x1c26`); the sm_90 dump's const-bank forms (`0xa26`,
`0x1a26`) are absent ([`sm90/instr/idp4a.md`](../../sm90/instr/idp4a.md) § Variants).  The
identical encoding is reachable through `IDP` with `.4A` on sm_120, which is the spelling the
measured code uses.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `IDP.4A.U8.U8 R10, R0, R1, R2` reproduces `dp4a` and
  `IDP.4A.U8.U8 R10, R0, R1, -R2` reproduces the negated accumulator, with all four
  `<U8|S8>.<U8|S8>` format combinations passing (`A4 = 0x01234567`, `B4 = 0x81828384`,
  `c = 5`) ([`test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py)).
- **RTX 5090** — the same test offsets and compares the assembled words against ptxas sm_120
  output for every 4A variant it emits, starting at `0x00000009000b7226` for
  `IDP.4A.U8.U8`.
- **RTX 5090** — result readiness is the ordinary FMA-Heavy LO boundary: gap 2 to ALU Lite,
  FMA Lite and FMA Heavy, ALU Heavy 3 fine / 4 coarse, and the gap-2 ALU-Heavy value is
  exactly `Ra` (`0x01010101` for the probe's `IDP.4A`), an early `Ra` bypass rather than a
  dot-product intermediate ([`fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary
  32-bit result).
- **RTX 5090** — leaf counter: +128 FMA Heavy per 128-instruction stream, nothing on ALU
  Heavy, ALU Lite or FMA Lite ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md)
  § FMA Heavy subpipe of physical Shared FMA Heavy); the family admission figure for the
  integer dot product is about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission).
- **Not measured**: a throughput curve for the mnemonic itself (only the family figure
  above), the uniform-B CLASS, and `.reuse` interaction with the scheduling tokens.
