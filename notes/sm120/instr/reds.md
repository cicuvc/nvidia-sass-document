# REDS — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`REDS` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x38c`, `0x198c`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Shared-memory atomic reduction on `mio_pipe` (`0x38c` register-base `atoms_reds__RaNonRZ`/`RaRZ`, `0x198c` uniform-base `atoms_reds_uniform_`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`).  All 3 `REDS` classes are **`ALTERNATE CLASS` aliases of `ATOMS` with `Rd` pinned to `RZ`** — they discard the old value rather than returning it, while retaining the shared-atomic `dst_wr_sb` slot in the encoding.

- **`REDSOP` (`[90:87]`):** `ADD=0`, `MIN=1`, `MAX=2`, `INC=3`, `DEC=4`, `AND=5`, `OR=6`, `XOR=7` (values `8..15` invalid; `ATOMS`-only exchange/CAS ops are excluded).
- **`REDSSIZE` (`[75:73]`):** `U32=0` (default), `S32=1`, `U64=2` (even-aligned `{Rb, Rb+1}`); `S64` is illegal for every `REDS` op.  Legality matrix:
  - `ADD`: `U32`, `S32`, `U64`.
  - `MIN`/`MAX`/`AND`/`OR`/`XOR`: **32-bit only** (`U32`/`S32`).
  - `INC`/`DEC`: **`U32` only** (modular wrap against `Rb`).
  - No native floating-point ops (`red.shared.add.f32` and `red.shared.{min,max}.u64` lower to `ATOMS.CAST.SPIN` / `ATOMS.CAST.SPIN.64` loops).
- **`STRIDE` (`[79:78]`):** scales the base GPR `Ra` by `X1=0` (default), `X4=1`, `X8=2`, or `X16=3`, computing shared address `Ra * stride + [URc +] imm24`.

## Measured behaviour

- **PTX→SASS lowering (`ptxas -arch=sm_120`, RTX 5090, GB202, sm_120):** `red.shared.{add,min,max,inc,dec,and,or,xor}.u32/s32` lowers to `ATOMS.* RZ, [UR4+off], Rb` (`0x198c`, bit-identical to `REDS`), whereas `red.shared.max.u64` and `red.shared.add.f32` lower to `ATOMS.CAST.SPIN.64` / `ATOMS.CAST.SPIN` CAS loops.  ([`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py).)
- **All 8 ops, `U64` & `STRIDE` / uniform-base verification (RTX 5090, GB202, sm_120):** 15/15 silicon checks pass across 32 concurrent lanes on one shared slot: `ADD.U32=528`, `MIN.S32=-16`, `MIN.U32=0`, `MAX.S32=15`, `MAX.U32=0xFFFFFFFF`, `INC` mod 10 `=2`, `DEC` mod 10 `=3`, `AND=0`, `OR=0xFFFFFFFF`, `XOR=0x12345658`, `ADD.U64=0x100000210`; lane 3 with `STRIDE` `.X4` (`[R4+0x100]` → `0x10c`), `.X8` (`[R4+0x200]` → `0x218`), `.X16` (`[R4+0x400]` → `0x430`), and uniform-base `[R4+UR6+0x0]` (`.X4`, `UR6=0x800` → `0x80c`) all land at the exact scaled shared offset (`=4`).  ([`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py).)

## sm_90 ↔ sm_120

`REDS` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `REDS` 4× |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `REDS` 2× |
| test / probe | [`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py) | exercises the instruction (presence only) |
| test / probe | [`tests/atom_order_test.cu`](../../../tests/atom_order_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `atoms_reds__RaNonRZ` *(ALT)* | `0x38c` | `[/op] /REDSSIZE("U32"):sz [ NonZeroRegister:Ra /STRIDE("X1"):stride + *:Ra_offset ] :Rb` |
| `atoms_reds__RaRZ` *(ALT)* | `0x38c` | `[/op] /REDSSIZE("U32"):sz [ ZeroRegister("RZ"):Ra + *:Ra_offset ] :Rb` |
| `atoms_reds_uniform_` *(ALT)* | `0x198c` | `[/op] /REDSSIZE("U32"):sz [ :Ra /STRIDE("X1"):stride + :Ra_URc + *:Ra_offset ] :Rb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32 + ((sz==`REDSSIZE@U64) || (sz==`REDSSIZE@"64"))*32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Ra_URc_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32 + ((sz==`REDSSIZE@U64) || (sz==`REDSSIZE@"64"))*32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32 + ((sz==`REDSSIZE@U64) || (sz==`REDSSIZE@"64"))*32` |
| `MEM_SCBD` | `NON_BARRIER_INT_INST` |
| `MEM_SCBD_TYPE` | `MEM_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@ATOMS`, ``SIDL_NAMES@ATOMS_URc` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`atoms_reds__RaNonRZ`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [90:87] | `op` | 4 | `op` |
| [75:73] | `sz` | 3 | `sz` |
| [23:16] | `Rd` | 8 | *255 |
| [31:24] | `Ra` | 8 | *Ra |
| [79:78] | `stride` | 2 | `stride` |
| [63:40] | `Ra_offset` | 24 | `Ra_offset` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `atoms_reds__RaNonRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `atoms_reds__RaNonRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `atoms_reds__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `atoms_reds__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32-bit sizes.) |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only unsigned 32-bit size.) |
| `atoms_reds__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32- and 64-bit sizes.) |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `atoms_reds__RaRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `atoms_reds__RaRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `atoms_reds__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `atoms_reds__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32-bit sizes.) |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only unsigned 32-bit size.) |
| `atoms_reds__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32- and 64-bit sizes.) |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `atoms_reds_uniform_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `atoms_reds_uniform_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `atoms_reds_uniform_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `atoms_reds_uniform_` | `OOR_REG_ERROR` | Register is out of range |
| `atoms_reds_uniform_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32-bit sizes.) |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only unsigned 32-bit size.) |
| `atoms_reds_uniform_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: The specified operation supports only 32- and 64-bit sizes.) |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `REDS`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
