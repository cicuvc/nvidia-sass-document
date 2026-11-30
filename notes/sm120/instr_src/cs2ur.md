## Semantics

**Special counter → uniform register:** `CS2UR URd, SRa` reads the special register selected by
the 8-bit index `SRa[79:72]` into uniform register `URd`; it is the uniform-datapath counterpart of
`CS2R` (same special-register operand), and `clock()`/`clock64()` emit `CS2R` for the
`SR_CLOCKLO`/`SR_CLOCKHI` counters ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).

1 CLASS in the sm120 dump (`cs2ur_`), type `INST_TYPE_COUPLED_MATH` on `udp_pipe` with
`MIN_WAIT_NEEDED` 0 and no `VIRTUAL_QUEUE` property.  The operand grammar carries an optional
`sz` size modifier (spelled `/QInteger("64")` in the dump) whose bit [80] widens both ends:
`IDEST_SIZE` is `32 + ((sz==64))*32` and `ISRC_A_SIZE` follows the same expression, so the
64-bit form moves a uniform-register pair and the dump raises `MISALIGNED_REG_ERROR` for it.
`src_rel_sb` and `dst_wr_sb` are both pinned `*7`, so the result has **no write scoreboard** and a
consumer must pad statically.  The mnemonic is Blackwell-only — absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions referenced from these notes).

## Measured behaviour

- **No `CS2UR`-specific measurement exists on any host** — no probe times, decodes from silicon or
  executes it.  The closest measured statement is scope: the RTX 5090 UDP topology note names
  `S2UR`/`CS2UR` among the cross-domain or decoupled producers and says its
  one-operation-per-clock results describe only the coupled scalar class and must not be applied
  to them ([`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes,
  § Fixed scalar UDP throughput) — while the sm120 dump labels `CS2UR`
  `INST_TYPE_COUPLED_MATH`.  No measurement resolves that labelling difference.
- **RTX 5090** — the counter reads a compiler emits for `clock()`/`clock64()` come from `CS2R`,
  the GPR form, not from `CS2UR`; `SR_CLOCKLO` was measured nonzero through the sibling `S2UR`
  read, the nearest verified special-register behaviour
  ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).
- **RTX 5090** — the `.64` alignment condition, the 32-vs-64-bit `IDEST_SIZE` and the missing
  write scoreboard are dump claims; only the `S2UR`/`CS2R` reads above are silicon-verified, so
  `CS2UR`'s dependent latency is unmeasured.
