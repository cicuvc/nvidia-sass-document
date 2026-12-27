# B2R — Barrier register → GPR move

<!-- notes-status -->
**Status:** active  
**Evidence:** sm90+sm120-silicon
**Tier confidence:** medium<br>
**Last verified:** 2026-12-27 (H100, SM90 diagnostic channel and RTX 5090)<br>
**Probe:** `tests/asm_construct/probe_b2r.py`, `semu/tests/h100_smoke.py --barrier`, `semu/tools/h800/barriers.py`<br>
**Open items:** 2 open item(s)  
**Audit:** `tools/notes_audit.py` · H100 and RTX 5090 compute kernels

## Conclusion

**Opcode mnemonic:** `B2R` = `0b1100011100` = **0x31c** | **Pipe:** `mio_pipe` (MIO_SLOW_OPS) | **VIRTUAL_QUEUE:** `$VQ_BAR_EXCH` (barrier-exchange, =33) | **INSTRUCTION_TYPE:** `DECOUPLED_RD_WR_SCBD` | CS or TRAP (dump) | since sm_70

Move data from the block's **barrier hardware** into a GPR. `B2R` reads barrier state into a register.

## Semantics — 3 modes via `stride`[79:78]
| mode | `BarmdBAR/RESULT/WARP` | SASS | use |
|------|-----------------------|------|-----|
| 0 | BAR | `B2R Rd, barname` | read named-barrier `barname` (0–15) state into `Rd` |
| 1 | RESULT | `B2R.RESULT Rd[, Pu]` | read the warp's latest result and its nonzero predicate |
| 2 | WARP | `B2R.WARP Rd` | low 11 bits of the result in observed compute kernels |

**RESULT mode is verified** — it is how `__syncthreads_count/and/or` extract the block-wide barrier reduction:
```
BAR.RED.POPC.DEFER_BLOCKING 0x0, P0 ;  B2R.RESULT R7        ; __syncthreads_count -> count in R7
BAR.RED.AND .DEFER_BLOCKING 0x0, P0 ;  B2R.RESULT RZ, P0    ; __syncthreads_and   -> bool in P0
BAR.RED.OR  .DEFER_BLOCKING 0x0, P0 ;  B2R.RESULT RZ, P0    ; __syncthreads_or    -> bool in P0
```

## Fields (128-bit)
| bits | field | value |
|------|-------|-------|
| [91]∥[11:0] | `opcode` | 0x31c |
| [14:12]/[15] | `Pg`/`Pg_not` | guard |
| [23:16] | `Rd` | dest GPR (32-bit) |
| [57:54] | `barname` | named barrier (BAR mode) |
| [79:78] | `stride`=mode | 0=BAR, 1=RESULT, 2=WARP |
| [83:81] | `Pu` | RESULT dest predicate |
| [112:110] | `dst_wr_sb` | scoreboard |
| [124:122]∥[109:105] | `opex` | scheduling |

`Rd` ≠ R254.

## Cross-comparison (barrier-state family)
| op | dir | what |
|----|-----|------|
| **B2R** | barrier→GPR | read barrier result / named-barrier / warp state |
| **R2B** | GPR→barrier | write named-barrier / warp state |
| **BMOV** (idx 56) | GPR↔convergence-barrier reg (B0–B15) | separate convergence-barrier move |
| **BAR.RED** | — | block reduction that B2R.RESULT reads |

## Latency (from sm_90_latencies.txt)
`mio_pipe`, `MIO_SLOW_OPS`. `VQ_BAR_EXCH` decoupled: B2R's GPR result is consumed via the write scoreboard.

## Evidence

[RTX 5090 payload layout and tests](../../sm120/arch/named_barrier_state.md).
The live BAR word exposes arrival events, a thread accumulator, explicit count
and operation. WARP matched RESULT[10:0] in the sampled cases. The bare BAR
spelling was confirmed with nvdisasm on synthetic sm_90 and sm_120 words.

### H100 converged controls

On 2026-12-27 one H100 launch per case, one CTA per launch, matched all
5,433 [per-thread words](../../../semu/tests/data/b2r_h100.jsonl.gz)
from the corresponding RTX 5090 controls. The test assembled the original
[probe bodies](../../../tests/asm_construct/probe_b2r.py) for sm_90,
including the Hopper parameter bank at byte 0x210.

| Case | H100 observation |
|---|---|
| entry | BAR, WARP, RESULT and Pu zero |
| arv-3 | `80402001`, `80404002`, `80406003`, then zero in order 2, 0, 3, 1 |
| tail-first | `80000501` with 5 waiting threads, then SYNC result 37 |
| POPC-17 | `90401103`, then result 17 |
| AND-128 | `a0400003`, then WARP `7ff` and RESULT `ffffffff` |
| OR-17 | `b0401103`, then WARP `7ff` and RESULT `ffffffff` |
| scan | exclusive prefixes 0, 32, 64 and 96 in arrival order |

The [opt-in H100 runner](../../../semu/tests/h100_smoke.py) accepts
`--barrier --out DIR`. It does not test divergent SYNC, R2B or issue timing.

### SM90 functional controls on the H800 channel

On 2026-12-27 the [SM90 capture](../data/h800/README.md) added 49 controls,
341 snapshots and 54,608 lane words. They cover all 16 IDs, two live IDs,
reopening the same ID with converged warps, and both implicit and explicit
targets at release. The 23 controls shared with the original 45-case suite
include three of the seven H100 cases above. All 3,328 words from `entry`,
`arv-3` and `scan` match the H100 readbacks. The other 26 controls use
separate observation points that require no scheduling delay.

With an explicit 1,024-thread target, 31 full warps arrive before the last
one is admitted. A reduction on ID 2 orders the reads of ID 3 and seeds
each warp's result with 32. Every lane reads the same live state.

| Operation | Live B2R | Last sender WARP and RESULT | After completion |
|---|---|---:|---|
| ARV | `0x8203e01f` | 1024 | 0 |
| SCAN with PT | `0x9203e01f` | 992 | 0 |

These samples exercise target bit 25, accumulation bit 17 and all five arrival
bits. The other warps read 32. Their reads are unordered with respect to the
last sender, so this does not establish retention across a later generation.
The post-release AND and OR controls also check RESULT = `0xffffffff`,
WARP = `0x7ff` and Pu = true for a true reduction. Issue locking and
observations during a blocking wait remain separate experiments.

## Verified encodings (sm_90, CUDA 13.1)
| Lo64 | Hi64 | Disassembly | source |
|------|------|-------------|--------|
| `0x000000000007731c` | `0x000e2800000e4000` | `B2R.RESULT R7` | **real** `__syncthreads_count` |
| `0x0000000000ff731c` | `0x000e240000004000` | `B2R.RESULT RZ, P0` | **real** `__syncthreads_and/or` |

Additional round-trip examples include `B2R R4, 0x3` (BAR) and `B2R.WARP R5`.
Decoder: `tools/decode_b2r_r2b.py` (real + round-trips pass). CUDA lowering examples: `tests/b2r_test.cu` (no R2B).

### PTX→SASS mapping
- `__syncthreads_count(p)` → `BAR.RED.POPC …` + `B2R.RESULT Rd`
- `__syncthreads_and(p)` → `BAR.RED.AND …` + `B2R.RESULT RZ, Pu`
- `__syncthreads_or(p)` → `BAR.RED.OR …` + `B2R.RESULT RZ, Pu`

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

## Open questions
- Do split arrivals or reuse of an ID before a blocked warp reads its result behave like the RTX 5090 probes?
- What other WARP fields, if any, are visible during context save?
