## Semantics

**Warp register-window reallocation:** `USETMAXREG.DEALLOC.CTAPOOL N` lowers the issuing warp's
absolute maximum GPR count to `N` and donates the difference to the CTA pool, while
`USETMAXREG.TRY_ALLOC.CTAPOOL UPu, N` raises it and reports success in `UPu`; these are the SASS
forms behind PTX `setmaxnreg.dec/inc.sync.aligned.u32`
([`sm90/instr/setmaxreg.md`](../../sm90/instr/setmaxreg.md) § PTX contract and lowering).

Two opcodes: `0x19c8` carries a 10-bit absolute count in `Sb[41:32]`, `0x13c8` takes it from
`URb[37:32]`.  `memType`[73:72] is 1 = DEALLOC / 2 = TRY_ALLOC (0/3 have no class), `watch`[74] is
the `.CTAPOOL` select and `UPu[83:81]` the alloc result (7 = none, the dealloc form); the sm90
dump names those two slots `num`/`sh`.  `IDEST_SIZE` is 0, the only pipe is `udp_pipe`, the type is
`INST_TYPE_DECOUPLED_RD_WR_SCBD` (`$VQ_UNORDERED`), so there is no data destination and only
`dst_wr_sb`/`req_bit_set` order it.  Conditions are CS-only plus an `URb` range check, and the
4 CLASS (`usetmaxreg__{Ib,URb}_{alloc,dealloc}`) omit the four `usetmaxregAlloc*` alternates the
sm90 dump also carries ([`sm90/instr/usetmaxreg.md`](../../sm90/instr/usetmaxreg.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — native bounds are `8 <= N <= C` for DEALLOC and `C <= N <= 256`
  for TRY_ALLOC; the wrong direction or `N<8` traps with CUDA 715, and `N=C` is a legal no-op
  ([`sm90/instr/setmaxreg.md`](../../sm90/instr/setmaxreg.md) § Device-verified SASS semantics).
- **RTX 5090** — the pool is warpgroup-sized: a four-warp producer group going 128→64 funded a
  four-warp consumer going 128→192 while 128→200 failed, and a contended request is all-or-none —
  one requester returned 1 and the other 0 over `128/128/128` lanes.
- **RTX 5090** — the immediate is a one-register-granular absolute count, not `N/8`: 129, 231 and
  232 were accepted, and the usable window is `R0..R(N-3)` — after DEALLOC 64 `R61` works and
  `R62` faults, after TRY_ALLOC 192 `R189` works and `R190` faults.
- **RTX 5090** — released-then-reacquired registers read back as zero (`0xdeadbeef` released by
  128→64 and reacquired by 64→128 returned 0) — an implementation observation, not a contract.
- **RTX 5090** — `.inc` is blocking only in software (`NOP` backoff,
  `TRY_ALLOC.CTAPOOL UP0, N`, `BRA.U !UP0, retry`), one non-blocking SASS attempt per issue;
  patching out the cubin's `EIATTR_REG_RECONFIG` marker changed nothing.
