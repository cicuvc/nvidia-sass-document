## Semantics

**Dependency barrier — a *counted* scoreboard wait.**  `DEPBAR.LE SBn, m {, S}` blocks issue
until scoreboard `SBn`'s outstanding count is `≤ m` **and** every scoreboard in the bitset
`S` drains to 0; the dump rejects `SBn ∈ S` and an invalid `sbidx`
(`ILLEGAL_INSTR_ENCODING_ERROR`).  A `req_bit_set` mask can only say "wait until SBn == 0",
so this is the partial drain software-pipelined async copies need; `DEPBAR {S}` drains the
listed scoreboards and `DEPBAR.ALL` drains all.

Four CLASSes: `depbar__LE`, `depbar__noLE`, `depbar_all_` (`0x91a`) and `depbar_ur_`
(`0x1d1a`, count from a uniform register — URb [39:32], S-list [53:48]).  Fields `le`[47],
`sbidx`[46:44], `cnt`[43:38], `scoreboard_list`[37:32]; `src_rel_sb`/`dst_wr_sb` pinned to
7 (DEPBAR never owns a scoreboard), and `batch_t=3` is illegal (`TABLES_opex_1`).

## Measured behaviour

- **GB202 (sm_120)** — counted wait verified without LDGSTS, bookkeeping SB0 with `wr=SB0`
  ops (2 MUFU ~18 cyc + 1 cold LDG ~500-1000 cyc = counter 3): `DEPBAR.LE SB0, 3` and
  `SB0, 1` both returned in ~10 cyc with the load still in flight (stale result), while
  `SB0, 0` waited ~500-1000 cyc for a valid result, like a `req={0}` consumer
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § Verified: silicon-verified, SM120).
- **SM120** — the `S` list forces 0 even when the LE part is satisfied (`DEPBAR.LE SB0, 63,
  {1}` waited for an SB1 load); `DEPBAR {S}` is a pure force-0 drain; `depbar_ur_` was
  verified with UR=0 (drains) versus UR=1 (proceeds early).
- **SM120** — sweeping `m` MUFU (~18 cyc) + `n` cold LDG (~330-370 cyc) gives a step
  function: ~10 cyc (DEPBAR+CS2R overhead) whenever `imm >= n`, ~330-370 cyc whenever
  `imm < n`, since the MUFUs have already drained
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § DEPBAR.LE immediate sweep).
- **GB202** — the `cp.async` lowering is 1:1 and counts **groups, not copies**: groups of
  4/1/2 copies emit `DEPBAR.LE SB0, 0x2/0x1/0x0` for `wait_group 2/1/0`, so `cnt` equals the
  `wait_group` argument.  Partial waits retire groups in order (`LE SB0,2` extended only by a
  slow position 0, `LE SB0,0` by any) and capacity is 54 committed incomplete groups per
  warp, the 55th stalling for the oldest; SB0/SB1 are independently accounted (108 total, 54
  each) and the counter increments per dynamic converged group, not per static commit PC
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § The cp.async / LDGSTS pipeline).
