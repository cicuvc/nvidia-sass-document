## Semantics

**GPR byte → predicate file.**  `R2P.Bsel PR, Ra, mask` writes the predicate register file from byte[`Bsel`] of `Ra`,
only for the predicates selected by `mask` (`mask` bit *i* → `P`*i* for `i = 0..6`); `PR` is a single-valued token for
the whole file and carries no encoding bits.  `Bsel` (`B3B0`) sits at [77:76] — `B0` is the default and is hidden in
the text — and selects byte `0..3` of `Ra` (`B0`=[7:0], `B1`=[15:8], `B2`=[23:16], `B3`=[31:24]).  The dump pins
`dst_wr_sb` to 7.  Unlike `P2R` there is no GPR destination at all (`IDEST_SIZE` 0): the instruction writes only the
predicate file, so the source note treats it as a file/merge update rather than an arithmetic predicate result.

The sm_120 dump carries 3 CLASS: `RRR` `0x204`, `RIR` `0x804` and `RUR` `0x1c04`.  The sm_90 const-bank `RCR`
`0xa04` / `RCxR` `0x1a04` shapes are absent, so the mask is a register, an immediate or a uniform register
([`sm90/instr/r2p.md`](../../sm90/instr/r2p.md) § Variant overview, § Fields (128-bit)).  Typical use is the mirror
of `P2R`: turn an integer bitmask back into predicates for branching, and restore a spilled PR file.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `R2P PR, R2, 0xa` sets P1 and P3 (mask `0xa`) from byte 0 of `R2` and leaves the
  other predicates unchanged ([`sm90/instr/r2p.md`](../../sm90/instr/r2p.md) § Semantics (verified)).
- **RTX 5090 (GB202, sm_120)** — all four `.Bsel` byte selectors (`B0`–`B3`) are silicon-verified
  with `R8 = 0x55aa3311` and `mask = 0x7f`: `R2P.B0 → 0x11`, `R2P.B1 → 0x33`, `R2P.B2 → 0x2a`
  (`0xaa & 0x7f`), `R2P.B3 → 0x55`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — its predicate-file update is *slower* than an arithmetic predicate result: an ALU-Lite selector or
  a `P2R` read sees it at 3 fine / **4 safe coarse**, and an instruction guard or a CBU branch only at 7 fine /
  **12 coarse**, whereas `IADD3.Pu`/`PSETP`/`PLOP3`/`HSETP2` reach the `P2R` path at **2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — the consolidated table states the same split: `R2P` whole-file merge 3 fine / **4 safe** to
  selector and `P2R`, 7 fine / **12 safe** to guard/CBU
  ([`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) § 8.2 ALU-Heavy
  predicate producer).
- **RTX 5090** — as a GPR-consuming ALU-Heavy op it belongs to the measured catalog's ALU-Heavy `int_pipe` group
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog); its own result is a
  predicate only, so no GPR bypass row exists for it.
- Round-trip decoder: [`../../../tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) (real RIR vectors plus
  byte-select round-trips).
