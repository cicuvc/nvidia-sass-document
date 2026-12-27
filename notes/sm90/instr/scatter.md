# SCATTER — Route bytes or halfwords into a register

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27 (H100 and H800 SXM5)<br>
**Probe:** `semu/tests/register_permute.py`, `tools/decode_scatter.py`<br>
**Open items:** 1 open item<br>
**Audit:** `tools/notes_audit.py` · SM90 functional controls

## Conclusion

`SCATTER` (opcode `0x218`) routes **enabled source elements** of `Ra`
according to packed indices in `Rb`. Start with `Rd = Rc` and replace
the destinations that receive a hit. PAIR and QUAD use the lane number
to select an index interval. All three sources come from the calling
thread. This operation has no data-memory side effect.

## Semantics

`SCATTER.<mode>.<elsize>.<idxsize>[.SP] Rd, Ra, Rb, Rc, vecidx, mask`

Number elements from the least significant bits. Let `w` be 8 or 16,
`N = 32 / w`, and `L` be 1 for THREAD, 2 for PAIR or 4 for QUAD.
Bit `i` of `mask` enables source element `i` of `Ra` and its index in `Rb`.
A zero mask returns `Rc`. The initial contents of `Rd` have no separate
role.

| `elsize` | `idxsize` | Source of the `N` consecutive indices |
|---|---|---|
| U8 | U4_H0, U4_H1 | four nibbles from low or high halfword of `Rb` |
| U8 | U8 | all four bytes of `Rb` |
| U16 | U4_B0 through U4_B3 | two nibbles from the selected byte of `Rb` |
| U16 | U8_H0, U8_H1 | two bytes from low or high halfword of `Rb` |

For each enabled source, extract the full unsigned index `x`, then compute

```python
span = N * (2 if sparse else 1)
base = span * (vecidx * L + lane_id % L)
p = x - base
```

Keep only `0 <= p < span`. In dense mode `p` is the destination element
number. If several sources select that position, **the lowest enabled
source number wins**. Misses leave `Rc` intact. For U8, QUAD and
`vecidx=1`, lanes 0–3 accept indices 16–19, 20–23, 24–27 and 28–31,
respectively. Lanes 4–7 repeat those intervals.

### Sparse packing

`.SP` doubles the logical span and accepts at most two enabled source
elements. Each group of four logical positions maps to a separate pair
of physical destinations. For each hit let `q = p // 4` and `r = p % 4`.
Only hits in the **same group** affect each other's placement.

| Hits in group `q` | Physical destination |
|---|---|
| One, including when the other hit is in a different group | `2*q + (r >> 1)` |
| Two distinct positions | lower index goes to `2*q`, higher to `2*q + 1` |
| Two identical positions | lowest source number wins at `2*q + (r & 1)` |

The two tie cases at `r=1,2` distinguish this behavior from packing a
single surviving hit after deduplication.

## Variant overview
| variant | opcode | note |
|---|---|---|
| `scatter_` | 0x218 | single class; all behavior via modifiers |

## Modifiers
| modifier | field | bits | enum | values |
|---|---|---|---|---|
| `mode` | iswzC | [82:81] | MODE_scatter | THREAD=0, QUAD=1, PAIR=2 (3 INVALID) |
| `elsize` | e | [72] | ELSIZE | U8=0, U16=1 (element width) |
| `idxsize` | constSizeU04 | [76:73] | IDXSIZE_scatter | U4_H0=0,U4_H1=1,U8=2,U4_B0=3,U4_B1=4,U4_B2=5,U4_B3=6,U8_H0=7,U8_H1=8 (9–15 INVALID) |
| `sparse` | input_reg_sz_32_dist | [90] | SPARSE | nosparse=0, SP=1 (structured-sparse mode) |
| `reuse_src_a/b/c` | (opex) | [124:122],[109:105] | REUSE | operand-reuse cache (via `TABLES_opex_4`) |
| `batch_t`,`usched_info` | opex | — | — | scheduling (fused into `TABLES_opex_4` with the reuse flags) |
| `pm_pred` | pm_pred | [103:102] | PM_PRED | perfmon predicate |

`vecidx` and `mask` are **operand slots**, not enum modifiers:
| operand | field | bits | width |
|---|---|---|---|
| `vecidx` | vecidx | [89:83] | 7-bit index |
| `mask` | mem | [80:77] | 4-bit source mask |

**elsize↔idxsize pairing** (CONDITIONS): `.U8` element → idxsize ∈ {U4_H0/H1, U8};
`.U16` element → idxsize ∈ {U4_B0..B3, U8_H0/H1}. `.U16` forbids the top 2 mask
bits (`mask ≤ 3` — only 2 halfword lanes). `.SP` allows at most two mask bits set
(mask ∈ {0..6,8,9,10,12}). For `k`-bit indices the legal vector numbers obey
`0 <= vecidx < 2^k / (L * span)` with integer division. Dense THREAD.U8.U4_H0
allows 0–3, THREAD.U8.U8 allows 0–63, and QUAD.U8.U4_H0 allows only 0.
QUAD.U8.U4_H0/H1 with `.SP` has no legal vector.

## Bit layout (128-bit map)
| bits | field | source |
|---|---|---|
| [124:122],[109:105] | opex | `TABLES_opex_4(batch_t,usched_info,reuse_a,reuse_b,reuse_c)` |
| [121:116] | req_bit_set | scoreboard wait mask |
| [115:113] | src_rel_sb | `*7` (no read scoreboard) |
| [112:110] | dst_wr_sb | `*7` (fixed-latency, no write scoreboard) |
| [103:102] | pm_pred | perfmon predicate |
| [91]∥[11:0] | opcode | 0x218 |
| [90] | sparse | SPARSE (SP) |
| [89:83] | vecidx | 7-bit index |
| [82:81] | mode | MODE_scatter (iswzC slot) |
| [80:77] | mask | 4-bit source mask (mem slot) |
| [76:73] | idxsize | IDXSIZE_scatter (constSizeU04 slot) |
| [72] | elsize | ELSIZE |
| [71:64] | Rc | source register C |
| [39:32] | Rb | source register B |
| [31:24] | Ra | source register A |
| [23:16] | Rd | destination register |
| [15] / [14:12] | Pg_not / Pg | predicate |

`INST_TYPE_COUPLED_MATH` + `src_rel_sb`/`dst_wr_sb` pinned to `*7` → a
**fixed-latency** op with no decoupled scoreboard (unlike the memory/async ops).

## Latency

The SM90 dump assigns `int_pipe`, `INST_TYPE_COUPLED_MATH` and no virtual
queue. These probes check values only. No scheduling threshold was measured.

## Evidence

The [SM90 captures](../data/register_permute/README.md) include 62,912
H100 output words from 291 distinct instruction words, covering all 52 legal
`(mode, elsize, idxsize, sparse)` combinations. These include 256
predicated-off destinations. H800 SXM5 repeated
`scatter/limits` and agreed on all 15,744 results. The
[Python model](../../../tools/decode_scatter.py) groups hits and sorts
indices. [semu](../../../semu/src/interpreter/common/register_permute.cpp)
uses pairwise comparisons and writes in descending source order.

In `scatter/windows`, threads 32–35 have the same `Rb=03020100` and
different `Ra` and `Rc`. With U8.U8, `vecidx=0` and `mask=f`, the outputs
are as follows. Each hit uses that thread's own input.

| Input or output | Lane 0 | Lane 1 | Lane 2 | Lane 3 |
|---|---|---|---|---|
| `Ra` | `04030201` | `14131211` | `24232221` | `34333231` |
| `Rc` | `afaeadac` | `bfbebdbc` | `cfcecdcc` | `dfdedddc` |
| THREAD | `04030201` | `14131211` | `24232221` | `34333231` |
| PAIR | `04030201` | `bfbebdbc` | `24232221` | `dfdedddc` |
| QUAD | `04030201` | `bfbebdbc` | `cfcecdcc` | `dfdedddc` |

In `column` the CTA shape is `(1,64,1)` and `threadIdx.x` is zero for
every thread. Substituting that value for the lane number would disagree
on 16 PAIR, 24 PAIR.SP, 26 QUAD and 28 QUAD.SP results in the first
four operations. All 256 results agree with the lane-based rule. The
remaining controls include a predicate split after lane 18.

`scatter/pairs` covers both orders of every pair of indices from 0 to 15.
For `SCATTER.THREAD.U8.U8.SP` with `vecidx=0`, `Ra=44332211` and
`Rc=ddccbbaa`, the first two source indices give these results.

| Indices in source order | `mask=1` | `mask=3` | Observation |
|---|---|---|---|
| 1, 1 | `ddccbb11` | `ddcc11aa` | tie uses the low bit |
| 2, 2 | `ddcc11aa` | `ddccbb11` | tie moves in the opposite direction |
| 1, 3 | `ddccbb11` | `ddcc2211` | ascending |
| 3, 1 | `ddcc11aa` | `ddcc1122` | descending |
| 2, 5 | `ddcc11aa` | `dd2211aa` | one hit in each group |

### Metadata for the sparse slots

[SPMETADATA](spmetadata.md) uses the same indices, lane window and mask.
It writes a 2:4 nibble per group starting from the default pair `(0,3)`.
Unfilled data slots in SCATTER.SP retain `Rc`. Use `RZ` to pad those
slots with zeros. The [H100 INT8 chain](../data/sparse_metadata/README.md)
tests all 64 ordered index pairs and consumes the resulting bytes with
`IMMA.SP`, including the cases with duplicate indices.

## History / retracted hypotheses

The earlier destination-mask hypothesis fails when a single enabled
source has a nonzero index. In `scatter/windows`, source 0 with index 2
and `mask=1` changes byte 2 to `11`. [GATHER](gather.md) and SCATTER
are not general inverses. GATHER can repeat a selection and SCATTER can
discard collisions. The [sparse library survey](../../../semu/docs/MATRIX.md)
found no examples of either operation in the sampled binaries.
The old synthetic U16.U8 and U8.U8_H0 examples violated the pairing rules
and have been replaced in the encoder tests.

## Open questions

- Which compiler or library paths emit register SCATTER? <!-- open-question: open no producer observed -->

