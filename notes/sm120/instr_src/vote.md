## Semantics

**Warp-wide vote / ballot.**  `VOTE[.ALL|.ANY|.EQ] Rd, Pu, [!]Pp` reduces the per-lane
source predicate `Pp` across the warp's active lanes and produces **both** a 32-bit ballot
mask in `Rd` (bit `i` = lane `i`'s `Pp`) **and** the vote boolean in predicate `Pu`.
`voteop`[73:72] picks the `Pu` reduction — ALL=0 (AND), ANY=1 (OR), EQ=2 (all active lanes
equal), INVALID3=3 (illegal, `ILLEGAL_INSTR_ENCODING_ERROR`) — while `Rd` is always the
ballot mask regardless of mode; either destination may be a sink (`Rd`=RZ, `Pu`=PT, then
omitted from the text).  The PTX `membermask` is dropped (as with `MATCH`), so the vote runs
over the hardware active-lane mask; `Pp` can be negated (`!Pp`) via bit[90].

Single CLASS `vote_`, opcode `0x806`, `Rd`[23:16], `Pu`[83:81], `Pnz`[89:87] (the *input*
predicate), `Pg` guard [14:12]/[15].  `int_pipe`, `INST_TYPE_COUPLED_MATH` with
`src_rel_sb`/`dst_wr_sb` pinned to 7 — fixed latency, no variable scoreboard.  ptxas emits
`VOTE.ANY Rd, PT, p` for `__ballot_sync`, `VOTE.ANY/ALL/EQ Pu, p` for
`__any`/`__all`/`__uni_sync`; only one destination is ever used in practice.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the ballot mask is per-active-lane: tid<16 gives
  0x0000FFFF, odd lanes 0xAAAAAAAA, all-true 0xFFFFFFFF, and `!P0` 0xFFFF0000; inside
  `@P2(tid<16)` with `P0 = tid<8` the mask is 0x000000FF, so inactive lanes never vote
  ([`sm90/instr/vote.md`](../../sm90/instr/vote.md) § Verified: silicon-verified semantics
  (SM120), probe [`test_vote.py`](../../../tests/asm_construct/test_vote.py)).
- **RTX 5090** — the reductions match the mode: `VOTE.ALL Pu` is AND (0 for tid<16, 1 for
  all-true), `VOTE.ANY Pu` is OR, `VOTE.EQ Pu` is all-active-equal.
- **RTX 5090** — latency discipline: `Pu` needs ~8-16 NOP of cross-pipe delay before an `@P`
  consumer (the same rule as `ELECT`), and an ISETP feeding `Pp` needs stall=13 because of
  the CBU predicate latency ([`sm90/instr/vote.md`](../../sm90/instr/vote.md) § Verified
  encodings / silicon-verified semantics).
- **RTX 5090** — placement: VOTE is a fixed-pipe, non-arithmetic helper, listed with
  `CS2R`/`IDE`/`LEPC`/`RPCMOV` as deliberately excluded from the GB202 scalar-math leaf
  catalog ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and
  method).  Decoder: [`decode_vote.py`](../../../tools/decode_vote.py).
