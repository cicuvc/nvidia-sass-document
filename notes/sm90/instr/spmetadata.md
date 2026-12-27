# SPMETADATA — Encode sparse scatter positions as 2:4 nibbles

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27 (H100 and H800 SXM5)<br>
**Probe:** `semu/tests/sparse_metadata.py`, `tools/decode_spmetadata.py`<br>
**Open items:** 1 open item<br>
**Audit:** `tools/notes_audit.py` · SM90 functional controls

## Conclusion

On Hopper, `SPMETADATA` (opcode `0x20e`) takes the **indices** used by
[SCATTER.SP](scatter.md) and describes the positions occupied by its
packed data. It emits one nibble for U16, two for U8, into a copy of
`Rc`. Each nibble encodes two distinct ascending positions in a group of
four. The [H100 FP16 and INT8 chains](../data/sparse_metadata/README.md)
use the resulting metadata in `HMMA.SP` and `IMMA.SP`.

## Semantics

`SPMETADATA.<mode>.<elsize>.<idxsize> Rd, Rb, Rc, vecidx, mask, destidx`

There is no `Ra` data operand. Each lane reads indices from its own `Rb`.
For U8, use `N=4` indices and the `U4_H0`, `U4_H1` or `U8` views. For U16,
use `N=2` indices and `U4_B0…B3` or `U8_H0…H1`. The suffix selects a
byte or halfword of `Rb`, numbered from the least significant end. Read
the corresponding 4- or 8-bit fields from low to high.

Exactly as for `SCATTER.SP`, `mask` enables **source positions**. At most
two may be enabled, and bits outside the `N` fields are illegal. The lane
selects a window of `2*N` indices. Let `L` be 1 for THREAD, 2 for PAIR and
4 for QUAD. The encoded modes are THREAD=0, QUAD=1, PAIR=2.

```python
base = 2*N * (vecidx * L + lane % L)
hits = [index[i] - base for i in range(N)
        if (mask >> i) & 1 and base <= index[i] < base + 2*N]
```

Group `g` covers relative indices `4*g` through `4*g+3`. Within each
group use the low two bits `x` of each hit. Build a nibble `lo | (hi << 2)`
using the following complete per-group table.

| Hits in this group | `x=0` | `x=1` | `x=2` | `x=3` |
|---|---|---|---|---|
| None | `0xc` | `0xc` | `0xc` | `0xc` |
| One `x` | `0xc` | `0xd` | `0x8` | `0xc` |
| Two equal `x` | `0xc` | `0x4` | `0xe` | `0xc` |
| Two distinct `i,j` | `min(i,j) + 4*max(i,j)` | same | same | same |

This is equivalent to starting with `(lo,hi) = (0,3)` and overwriting
the slots where `SCATTER.SP` places data. A single hit chooses its slot
by `x >> 1`, a duplicate by `x & 1`, and distinct hits in the same group
by ascending index. Two hits in different groups each follow the single
hit rule. A collision keeps the lower-numbered source's data in
`SCATTER.SP`. The metadata itself depends only on the indices.

Replace the field of `Rc` beginning at bit `2*N*destidx`. U16 uses a
four-bit field (`destidx=0…7`), U8 an eight-bit field (`destidx=0…3`)
with group 0 in the low nibble. Every field is **overwritten even on an
empty mask**, giving `0xc` or `0xcc`. Other bits pass through unchanged.
Unfilled data slots in `SCATTER.SP` keep that instruction's own `Rc`,
so use `RZ` there for zero padding.

## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `spmetadata_` | `0x20e` | `[/mode] [/elsize] [/idxsize] :Rd :Rb :Rc *:vecidx *:mask *:destidx` |

## Properties

| property | value(s) |
|---|---|
| `IDEST2_OPERAND_MAP` | `(1<<IOPERAND_MAP_NON_EXISTENT_OPERAND)` |
| `IDEST2_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_NON_EXISTENT_OPERAND)` |
| `IDEST2_SIZE` | `0` |
| `IDEST_OPERAND_MAP` | `(1<<INDEX(Rd))` |
| `IDEST_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_INTEGER)` |
| `IDEST_SIZE` | `32` |
| `IERRORS` | `(1<<IERROR_ILLEGAL_INSTR_DECODING)+(1<<IERROR_OOR_REG)+(1<<IERROR_PC_WRAP)+0` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_OPERAND_MAP` | `(1<<IOPERAND_MAP_NON_EXISTENT_OPERAND)` |
| `ISRC_A_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_NON_EXISTENT_OPERAND)` |
| `ISRC_A_SIZE` | `0` |
| `ISRC_B_OPERAND_MAP` | `(1<<INDEX(Rb))` |
| `ISRC_B_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_INTEGER)` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_OPERAND_MAP` | `(1<<INDEX(Rc))` |
| `ISRC_C_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_INTEGER)` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_OPERAND_MAP` | `(1<<IOPERAND_MAP_NON_EXISTENT_OPERAND)` |
| `ISRC_E_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_NON_EXISTENT_OPERAND)` |
| `ISRC_E_SIZE` | `0` |
| `MASK_INSTR_PREDICATE` | `(1)` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@SPMETADATA_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`spmetadata_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [82:81] | `iswzC` | 2 | `mode` |
| [72:72] | `e` | 1 | `elsize` |
| [76:73] | `constSizeU04` | 4 | `idxsize` |
| [23:16] | `Rd` | 8 | `Rd` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Rc` | 8 | `Rc` |
| [89:83] | `vecidx` | 7 | `vecidx` |
| [80:77] | `mem` | 4 | `mask` |
| [63:61] | `destidx` | 3 | `destidx` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_9(batch_t,usched_info,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid idxsize field value |
| `spmetadata_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `spmetadata_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `spmetadata_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b, reuse_src_c |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_H0, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_H1, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_B0, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_B1, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_B2, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U4_B3, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U8, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U8_H0, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U8, and idxsize=U8_H1, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_H0, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_H1, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_B0, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_B1, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_B2, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U4_B3, then #VecIdxU07 <= 3) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U8, then #VecIdxU07 <= 63) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U8_H0, then #VecIdxU07 <= 63) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=THREAD, elsize=U16, and idxsize=U8_H1, then #VecIdxU07 <= 63) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_H0, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_H1, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_B0, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_B1, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_B2, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U4_B3, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U8, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U8_H0, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U8, and idxsize=U8_H1, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_H0, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_H1, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_B0, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_B1, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_B2, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U4_B3, then #VecIdxU07 <= 1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U8, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U8_H0, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=PAIR, elsize=U16, and idxsize=U8_H1, then #VecIdxU07 <= 31) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U8, and idxsize=U8, then #VecIdxU07 <= 7) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U8, and idxsize=U8_H0, then #VecIdxU07 <= 7) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U8, and idxsize=U8_H1, then #VecIdxU07 <= 7) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_H0, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_H1, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_B0, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_B1, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_B2, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U4_B3, then #VecIdxU07 <= 0) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U8, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U8_H0, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If mode=QUAD, elsize=U16, and idxsize=U8_H1, then #VecIdxU07 <= 15) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The combination of mode=QUAD, elsize=U8, and idxsize=U4* is illegal.) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .elsize is .U8, .idxsize must be one of:  U4_H0...1, or U8) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .elsize is .U16, .idxsize must be one of:  U4_B0...3, or U8_H0...1) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: No more than 2 bits of the mask may be set) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: 16-bit elements cannot have the upper 2 bits of the mask set) |
| `spmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If elsize is U8, #DestU03 must be < 4) |

## Measured behaviour

[Raw controls and reproduction](../data/sparse_metadata/README.md) ·
[Python reference](../../../tools/decode_spmetadata.py) ·
[semu](../../../semu/src/interpreter/common/register_permute.cpp)

H100 produced 56,000 single-instruction result words, including 256
predicate-off controls, across 234 distinct target words and all 25 legal
`(mode,elsize,idxsize)` combinations. The `1×64×1` block varies lane while
`threadIdx.x` stays zero. H800 SXM5 repeated the `spmetadata/fields`
kernel with all 8,448 results identical. The dump assigns `int_pipe`.
The probes cover values and routing only.

In `chain/int8` each of the 64 ordered pairs from 0 through 7 occurs
once. Both SPMETADATA and SCATTER.SP use `THREAD.U8.U8` with `mask=3`,
`vecidx=0` and `Rc=RZ`. For every row the sparse data matched two dense
SCATTERs followed by [GATHER](gather.md) with the generated byte.

| Indices | Metadata byte | Packed data | Explanation |
|---|---|---|---|
| 0,0 | `cc` | `00000002` | first source wins, other group empty |
| 1,1 | `c4` | `00000400` | first source in upper slot |
| 2,2 | `ce` | `00000006` | first source in lower slot |
| 1,6 | `8d` | `fb000005` | one hit in each group |
| 3,1 | `cd` | `000008fc` | reorder by index |

[GENMETADATA](genmetadata.md) ranks all four values, including zeros.
Its MAXABS metadata on the zero-filled dense reconstruction differed
from the SPMETADATA byte for **56/64** rows. The padded SCATTER.SP data
and SPMETADATA indices together reconstructed the intended matrix in
all 256 signed INT8 dot products with 32-bit accumulators.

## Architecture relationship

The SM80 and SM89 dumps also list this mnemonic. The SM100 and SM120
dumps have no SPMETADATA variant. Only SM90 is covered by these controls.

## Open questions

- Which compiler or library paths emit SPMETADATA? <!-- open-question: open no producer observed -->
