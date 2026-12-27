# GENMETADATA — Choose two positions per four register elements

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27 (H100 and H800 SXM5)<br>
**Probe:** `semu/tests/sparse_metadata.py`, `tools/decode_genmetadata.py`<br>
**Open items:** 1 open item<br>
**Audit:** `tools/notes_audit.py` · SM90 functional controls

## Conclusion

On Hopper, `GENMETADATA` (opcode `0x242`) ranks the values in `Ra` and `Rb`
in groups of four. For each group it writes **two indices** into a copy of
`Rc`. The default U2 pair is a canonical 2:4 metadata nibble. [GATHER](gather.md)
can use it to select the corresponding values. The [H100 FP16 chain](../data/sparse_metadata/README.md)
checks this pair against a second path that sorts by value, restores the
canonical order and feeds both data and metadata to `HMMA.SP`.

## Semantics

`GENMETADATA.<func>.<fmt>.<idxsize>.<num>[.SEQ][.SORTIDX] Rd, Ra, Rb, Rc, vecidx6, mdidx`

The source is `Ra | (Rb << 32)` with the first element in the low bits.
Group `g` starts at element `4*g`. Element numbers within a group run from
0 to 3. The operation is local to one lane and uses no data memory.

| Field | Encoded values in order from zero |
|---|---|
| `func` | MAX, MAXABS, MIN, MINABS |
| `fmt` | F16, E8M7, U8, S8, U4, S4, E6M9 |
| `idxsize` | U2, U4, U8 |
| `num` | 1G, 2G, 4G |

### Selection and order

Order the four elements by increasing comparison key. Take the **last**
two for MAX or MAXABS, the **first** two for MIN or MINABS.

- U4/U8 use unsigned order. S4/S8 use two's complement. Signed ABS compares
  `(abs(x), x)`, so `-1` precedes `+1`, and `-128` has magnitude 128.
- F16, E8M7 and E6M9 use sign and magnitude. The infinity magnitudes are
  `0x7c00`, `0x7f80` and `0x7e00` respectively. Subnormals retain their
  order. `-0` precedes `+0`. ABS clears the sign before comparison, including
  for zero.
- Equal numeric keys use ascending source index. Thus MAX retains indices
  2 and 3 when all four numbers tie, while MIN retains 0 and 1.
- Every tested NaN outranks numbers for **both** extrema, across signs,
  payloads and signaling bits. Put NaNs at the selected end of the list,
  in **descending** source-index order. With four NaNs MAX retains 0 and 1,
  MIN retains 2 and 3.

By default, reorder the two winners by increasing **source index**. With
`.SORTIDX`, emit the two in increasing **comparison order**. This can
reverse a pair even when the selected set is identical. For `(1,-4,-2,3)`,
MAXABS selects positions `(1,3)` by default and `(3,1)` with `.SORTIDX`.
Only the former is the ordered nibble expected by the sparse matrix path.

### Placement

Let `n` be the number of groups and `k` the index width. The two low bits of
each index select the element. `vecidx6` and `.SEQ` supply the high bits.
The start position is in units of indices and rounds **down to an even
index**, including for 2G and 4G.

```python
Rd = Rc
for g in range(n):
    base = 4 * (vecidx6 * n + g if seq else vecidx6)
    x, y = winners[g]
    pair = (base + x) | ((base + y) << k)
    shift = ((mdidx & ~1) + 2*g) * k
    mask = ((1 << (2*k)) - 1) << shift
    Rd = (Rd & ~mask) | (pair << shift)
```

Legal combinations satisfy `4*n*element_width <= 64`, `mdidx <= 32/k - 2*n`
and `4*(vecidx6 + 1)*(n if seq else 1) <= 2**k`. The last two bounds
apply to the encoded immediates before rounding. `GATHER` consumes only
the low two bits per index with the matching stride and start position.

## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `genmetadata_` | `0x242` | `[/func] [/fmt] [/idxsize] [/num] /SEQ("noseq"):seq /SORTIDX("nosortidx"):sortidx :Rd :Ra :Rb :Rc *:vecidx6 *:mdidx` |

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
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_OPERAND_MAP` | `(1<<INDEX(Ra))` |
| `ISRC_A_OPERAND_TYPE` | `(1<<IOPERAND_TYPE_INTEGER)` |
| `ISRC_A_SIZE` | `32` |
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
| `SIDL_NAME` | ``SIDL_NAMES@GENMETADATA_Rb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`genmetadata_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:72] | `num` | 2 | `func` |
| [62:60] | `fmt` | 3 | `fmt` |
| [76:75] | `size` | 2 | `idxsize` |
| [54:53] | `num` | 2 | `num` |
| [55:55] | `seq` | 1 | `seq` |
| [74:74] | `sh` | 1 | `sortidx` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Rc` | 8 | `Rc` |
| [89:84] | `vecidx6` | 6 | `vecidx6` |
| [81:78] | `mdidx` | 4 | `mdidx` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid idxsize field value |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid num field value |
| `genmetadata_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `genmetadata_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `genmetadata_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `genmetadata_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Selection of modifiers supports only up to 1G) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Selection of modifiers supports only up to 1G) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Selection of modifiers supports only up to 2G) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Selection of modifiers supports only up to 2G) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U2, and num=1G, then #VecIdxU06 <= 0 and #MDidxU04 <= 14) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U2, and num=2G, then #VecIdxU06 <= 0 and #MDidxU04 <= 12) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U2, and num=4G, then #VecIdxU06 <= 0 and #MDidxU04 <= 8) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U4, and num=1G, then #VecIdxU06 <= 3 and #MDidxU04 <= 6) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U4, and num=2G, then #VecIdxU06 <= 3 and #MDidxU04 <= 4) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U4, and num=4G, then #VecIdxU06 <= 3 and #MDidxU04 <= 0) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U8, and num=1G, then #VecIdxU06 <= 63 and #MDidxU04 <= 2) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is unspecified, idxsize=U8, and num=2G, then #VecIdxU06 <= 63 and #MDidxU04 <= 0) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U2, and num=1G, then #VecIdxU06 <= 0 and #MDidxU04 <= 14) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U4, and num=1G, then #VecIdxU06 <= 3 and #MDidxU04 <= 6) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U4, and num=2G, then #VecIdxU06 <= 1 and #MDidxU04 <= 4) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U4, and num=4G, then #VecIdxU06 <= 0 and #MDidxU04 <= 0) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U8, and num=1G, then #VecIdxU06 <= 63 and #MDidxU04 <= 2) |
| `genmetadata_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If SEQ is specified, idxsize=U8, and num=2G, then #VecIdxU06 <= 31 and #MDidxU04 <= 0) |

## Measured behaviour

[Raw controls and reproduction](../data/sparse_metadata/README.md) ·
[Python reference](../../../tools/decode_genmetadata.py) ·
[semu](../../../semu/src/interpreter/common/register_permute.cpp)

H100 produced 79,872 single-instruction result words, including 192
predicate-off controls, across 247 distinct target words. The probes cover
all 68 legal `(fmt,idxsize,num,seq)` shapes, the four functions, both
ordering modes and the 32×32 ordered floating-point pairs in
`genmetadata/float`. H800 SXM5 repeated `genmetadata/fields` with all
10,496 results identical. The dump assigns `int_pipe`. These probes measure
final register values only.

In `genmetadata/roles`, row 9 has `Ra=04030201`, `Rb=08070605` and
`Rc=abcd1234` in hexadecimal. Both groups choose positions 2 and 3.

| MAX format | `vecidx6,mdidx` | Default `Rd` | `.SEQ` `Rd` |
|---|---|---|---|
| U8.U4.2G | 1,2 | `ab767634` | `abfeba34` |
| U8.U8.2G | 2,0 | `0b0a0b0a` | `17161312` |

On row 10 the first U8 group is `(4,3,2,1)`. Its U2 MAX nibble is `0x4`
and its MAX.SORTIDX nibble is `0x1`. The all-zero control gives `0xe`
for MAX and `0x4` for MIN.

## Architecture relationship

The SM100 [encoding](../../sm100/instr/genmetadata.md) changes the field
widths and has no such `.SEQ` or `.SORTIDX` flags. This reference and the
execution path in semu are scoped to SM90. The SM80 and SM89 occurrences
have not been tested here.

## Open questions

- Which compiler or library paths emit GENMETADATA? <!-- open-question: open no producer observed -->
