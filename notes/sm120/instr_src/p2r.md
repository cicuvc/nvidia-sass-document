## Semantics

**Predicate file → GPR byte.**  `P2R.Bsel Rd, PR, Ra, mask` yields `Rd = Ra` with byte[`Bsel`] replaced by
`(predicate_file & mask) | (Ra_byte & ~mask)`: `mask` bit *i* (`0..6`) selects `P`*i*, bit 7 of
`PR` always reads as **0** (there are no condition codes beyond `P0`–`P6`, and `PT` is not
exposed at bit 7; setting `mask` bit 7 clears bit 7 of the destination byte to 0, while leaving
`mask` bit 7 clear preserves `Ra`'s bit 7).  Mask bits above bit 7 (`mask > 0xff`) are ignored —
only the single byte selected by `Bsel` is modified.  `PR` is a single-valued token standing for
the whole predicate register file (it has no encoding bits).  `Bsel` (`B3B0`) sits at [77:76] and
picks which of the four GPR bytes is written — `B0` is the default and is hidden in the text.
`IDEST_SIZE` is 32, `Ra`/`Rb` must not be `R254`, and the dump pins `dst_wr_sb` to 7 (no write
scoreboard of its own; `INST_TYPE_COUPLED_MATH`).

The sm_120 dump carries 4 CLASS: `RRR` `0x203`, `RuIR` `0x803`, `RUR` `0x1c03`, plus the `p2r_simple_` ALT that pins
the merge base and mask and therefore packs straight into `B0`.  The sm_90 const-bank shapes (`RCR` `0xa03`, `RCxR`
`0x1a03`) are absent, so the mask is a register, an immediate or a uniform register
([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Variant overview, § Fields (128-bit)).  This is the predicate
save/restore primitive: spill the PR file into a byte of a scratch GPR before clobbering predicates, and merge it
back with `R2P`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `P2R R3, PR, R0, 0x7f` packs P0–P6 (mask `0x7f`) into byte 0 of `R3` and leaves the
  other bytes from `R0` ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Semantics (verified)); the `.B1`/`.B2`/`.B3`
  suffixes really move that byte, landing it in successive positions of the stored dword
  ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Behavior of non-default Bsel).
- **RTX 5090 (GB202, sm_120)** — bit 7 of `PR` always reads as `0` and mask bits above `0xff`
  are ignored: with `P0..P6 = 0` and `R8 = 0x112233ff`, `mask = 0x7f` yields `0x11223380`
  (preserving `R8[7]`) while `mask = 0xff` and `0xffffffff` both yield `0x11223300`; with
  `P0..P6 = 1`, `mask = 0xff` and `0xffffffff` both yield `0x1122337f`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — GPR write→read visibility (poison-register method): an isolated `P2R; STG.E` pair is fresh at min
  stall **1**, but inside a store burst it needs **3** (different destination register) to **4** (same register
  reused); the stale read is the *register write* edge, not a stale predicate read — `ISETP.F; ISETP.T; P2R` is
  fresh at stall=1, and long `.reuse`/`.URb` chains are hand-scheduled at stall 8
  ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Scheduling: P2R → STG.E register-write visibility (SM120 empirical)).
- **RTX 5090** — as an ALU-Heavy producer its GPR result reaches an ALU-Heavy `IADD3` at **gap 2**, an ALU-Lite
  consumer at 3 fine / **4 safe coarse** and an FMA-Lite consumer at 3 fine / **4 safe coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — on the read side an arithmetic ALU-Heavy predicate (`IADD3.Pu`/`PSETP`/`PLOP3`/`HSETP2`) loops back
  into the `P2R` read at **gap 2** while an `R2P` file update needs 3 fine / **4 coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix); an `FSETP`/`ISETP`/`IADD`-`Pu`
  producer reaches a `P2R` read at 3 fine / **4 coarse** ([`alulite_latency.md`](../alulite_latency.md) § Predicate
  results).
- Round-trip decoder: [`../../../tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) (real RIR vectors plus
  RRR/byte-select round-trips).
