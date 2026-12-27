# GATHER — Select two elements from each four-element register group

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27 (H100 and H800 SXM5)<br>
**Probe:** `semu/tests/register_permute.py`, `tools/decode_gather.py`<br>
**Open items:** 1 open item<br>
**Audit:** `tools/notes_audit.py` · SM90 functional controls

## Conclusion

`GATHER` (opcode `0x241`, `e=0`) selects two elements per group from the
calling thread's registers. `Ra` supplies the low 32 bits of the source,
`Rb` supplies the high 32 bits **and** the default destination, and `Rc`
holds packed indices. The instruction accesses no data memory. The same
opcode with `e=1` selects [BITEXTRACT](bitextract.md).

## Semantics

`GATHER.<datasize>.<idxsize>.<num> Rd, Ra, Rb, Rc, mdidx, dstbyte, srchalf`

Number elements starting at the least significant bit. Let `w` be the element
width in bits, `k` the index width, `g` the group count, and `n = 2*g*w` the
number of output bits. On SM90 each index selects one of four elements.
U4 and U8 increase the **stride** between indices. Only the low two bits of
each index select data. Repeated indices produce repeated values.

```python
data = Ra | (Rb << 32)
if n == 8 and srchalf:
    data >>= 16
first = mdidx & ~1
packed = 0
for i in range(2 * g):
    sel = (Rc >> ((first + i) * k)) & 3
    src = 4 * (i // 2) + sel
    value = (data >> (w * src)) & ((1 << w) - 1)
    packed |= value << (w * i)
start = (8 * dstbyte // n) * n
Rd = (Rb & ~(((1 << n) - 1) << start)) | (packed << start)
```

| Result width | Formats | Data | Placement in `Rb` |
|---|---|---|---|
| 8 bits | `.4.1G` | `srchalf` chooses the low or high 16 bits of `Ra` | replace byte `dstbyte` |
| 16 bits | `.4.2G`, `.8.1G` | `Ra` | replace the low half for `dstbyte=0,1` or high half for `2,3` |
| 32 bits | `.4.4G`, `.8.2G`, `.16.1G` | `Ra` then `Rb` | replace the whole word |

The choice of `srchalf` has no effect for 16- and 32-bit results.
**Metadata starts on an even index**, including 2G and 4G. A 4G operation
with `mdidx=3` reads indices 2 through 9. The legal upper bound still
applies to the encoded value before alignment.

## Variant overview
| variant | opcode | note |
|---|---|---|
| `gather_` | 0x241 | single class; all behavior via modifiers |

## Modifiers
| modifier | field | bits | enum | values |
|---|---|---|---|---|
| `datasize` | datasize | [62:61] | DATASIZE | 16=0, 8=1, 4=2 (3 INVALID) — element bit-width |
| `idxsize` | size | [76:75] | IDXSIZE | U2=0, U4=1, U8=2 (3 INVALID) — index bit-width |
| `num` | num | [54:53] | NUM_GROUPS | 1G=0, 2G=1, 4G=2 (3 INVALID) — group count |
| `reuse_src_a/b/c` | (opex) | [124:122],[109:105] | REUSE | operand-reuse (via `TABLES_opex_4`) |
| `batch_t`,`usched_info` | opex | — | — | scheduling (fused into `TABLES_opex_4`) |
| `pm_pred` | pm_pred | [103:102] | PM_PRED | perfmon predicate |

Operand slots (immediates, not enums):
| operand | field | bits | width |
|---|---|---|---|
| `mdidx` | mdidx | [81:78] | 4-bit metadata index |
| `dstbyte` | dstbyte | [58:57] | 2-bit dest-byte selector |
| `srchalf` | srchalf | [56] | 1-bit source-half selector |

**datasize↔num** (CONDITIONS): `.16` → only `1G`; `.8` → up to `2G`; `.U8` idx →
up to `2G`. **idxsize×num → max mdidx** table caps the index (finer index = more
entries): U2/1G→≤14, U2/2G→≤12, U2/4G→≤8; U4/1G→≤6, U4/2G→≤4, U4/4G→≤0;
U8/1G→≤2, U8/2G→≤0. `.reuse` forbids the `?DRAIN`/`?WAITn_END_GROUP` usched tokens
(shared with all coupled-math ALU ops).

## Bit layout (128-bit map)
| bits | field | source |
|---|---|---|
| [124:122],[109:105] | opex | `TABLES_opex_4(batch_t,usched_info,reuse_a,reuse_b,reuse_c)` |
| [121:116] | req_bit_set | scoreboard wait mask |
| [115:113] | src_rel_sb | `*7` (no read scoreboard) |
| [112:110] | dst_wr_sb | `*7` (fixed-latency) |
| [103:102] | pm_pred | perfmon predicate |
| [91]∥[11:0] | opcode | 0x241 |
| [81:78] | mdidx | 4-bit metadata index |
| [76:75] | idxsize | IDXSIZE (size slot) |
| [73] | size | `*0` (pinned) |
| [72] | e | 0 (pinned) |
| [71:64] | Rc | source register C |
| [62:61] | datasize | DATASIZE |
| [58:57] | dstbyte | 2-bit dest-byte selector |
| [56] | srchalf | 1-bit source-half selector |
| [54:53] | num | NUM_GROUPS |
| [39:32] | Rb | source register B |
| [31:24] | Ra | source register A |
| [23:16] | Rd | destination register |
| [15] / [14:12] | Pg_not / Pg | predicate |

Fixed-latency (`src_rel_sb`/`dst_wr_sb` pinned `*7`, `COUPLED_MATH`, no VQ).

## Latency

The SM90 dump assigns `int_pipe`, `INST_TYPE_COUPLED_MATH` and no virtual
queue. The functional probes use conservative scheduling. They measure no
latency, throughput or operand reuse timing.

## Evidence

The [SM90 captures](../data/register_permute/README.md) contain 18,272
H100 output words from 223 distinct operation words across all 17 format
combinations. These include 192 predicated-off destinations that retained
their original values. The H800 SXM5 repeated `gather/offsets`, including each of
the 123 legal `(w,k,g,mdidx)` combinations. All 7,872 results agreed.
The [Python model](../../../tools/decode_gather.py) and
[semu](../../../semu/src/interpreter/common/register_permute.cpp) replay
the same inputs.

For row 3 of `gather/packing`, `Ra=76543210`, `Rb=fedcba98`,
`Rc=76543210` in hexadecimal.

| Format | `mdidx, dstbyte, srchalf` | `Rd` |
|---|---|---|
| `.4.U4.1G` | `0, 2, 1` | `fe54ba98` |
| `.4.U4.2G` | `0, 3, 1` | `7610ba98` |
| `.8.U4.2G` | `0, 0, 0` | `fedc3210` |
| `.4.U4.4G` | `0, 0, 0` | `fe987610` |

Row 0 of `gather/offsets` uses the same data with `Rc=e4e4e4e4`.
`.4.U2.1G` with `1, 2, 1` returns `fe54ba98`. Starting at index 1
would have returned `fe65ba98`.

### Structured sparsity on H100

The [FP16 and INT8 chains](../data/sparse_metadata/README.md) exercise
GATHER with metadata produced at runtime. For `(1,-4,-2,3)` the default
[GENMETADATA](genmetadata.md) MAXABS nibble `0xd` selects `(-4,3)`.
With U8 and SORTIDX the two bytes `03 01` select `(3,-4)`.
SPMETADATA and SCATTER.SP recover the ordered nibble and values consumed
by `HMMA.SP`. For INT8, dense SCATTER followed by GATHER with SPMETADATA
matched SCATTER.SP for all 64 ordered index pairs.

## History / retracted hypotheses

The first model advanced one metadata entry per unit of `mdidx`. It
matched the endpoint-only probes, then failed 3,100 of 7,872 offset
samples. Clearing bit 0 of `mdidx` resolved all of them. The earlier
sparsity hypothesis was based on the instruction names and ordering in
the dump. The operation does implement a 2-of-4 selection. Its use in
actual library kernels remains unconfirmed in the [sparse library survey](../../../semu/docs/MATRIX.md).
[SCATTER](scatter.md) has
separate mask, collision and compression rules.

## Open questions

- Which compiler or library paths emit register GATHER? <!-- open-question: open no producer observed -->

