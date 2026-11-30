# UTMASTG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMASTG` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13b5`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Tensor store** — the SASS lowering of PTX `cp.async.bulk.tensor…` in the store direction (shared::cta →
global): one elected thread launches an asynchronous 1D–5D tensor-tile copy from shared to global driven by
a 128-byte tensor-map descriptor.  Unlike the load there is **no mbarrier, no `URc` operand and no
multicast**: stores complete through the **bulk-async group** (`UTMACMDFLUSH` + `DEPBAR.LE`).  Opcode
`0x13b5` — a single opcode, with no 0x15b4/0x13b4-style split
([`sm90/instr/utmastg.md`](../../sm90/instr/utmastg.md) § Variant overview) — pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`,
virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UTMASTG.<dim>[.IM2COL] [URb], [URa] [, desc[URe]]`: `URb` is the shared source plus the tile
**coordinate** block (`Ra_URb`, multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer
(`Sa`, 2-register aligned), `desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 =
shared source, URb+1 = coord[1] (dim1), URb+2 = coord[0] (dim0)}** — reversed against the PTX `{c0, c1}`
operand, with no mbarrier slot because stores have no consumer barrier.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4, 5–7 INVALID), `im2col` (`fc` [82], 3D/4D/5D
only), `memdesc` [76]; there is no `sz`[75] or `Ra_URc`[69:64] field.  `ISRC_B_SIZE = 64 + {2D:+32…5D:+128}` —
base **64**, against UTMALDG's 96, because the load also carries the shared-destination register in `URb`.
`rd_sb=1` on every store protects the **shared source** from a later writer (WAR) until the engine has read
it — exactly what `cp.async.bulk.wait_group.read` waits on; `dst_wr_sb` is always 7.  The sm_120 dump has
four CLASSes on the unchanged opcode (`utmastg_`, `utmastg_desc_`, plus ALT `_one_` siblings) and adds a
`mode` enum `MODE_utmastg` with **`.SCATTER4`** (`only with .2D tensors`) alongside `.TILED`/`.IM2COL`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — [`test_utmastg.py`](../../../tests/asm_construct/test_utmastg.py) reproduces
  `UTMASTG.2D` end-to-end: fill the shared tile → single `UTMASTG.2D [UR8], [UR16]` → `UTMACMDFLUSH` →
  `DEPBAR.LE SB0, 0x0` (bulk_group completion, **no mbarrier**).  No retry handshake and no special usched
  are needed (plain `?trans1` works — contrast `UTMALDG`, which needs `?WAIT12_END_GROUP`); coords `{0,0}`
  and `{0,8}` confirm `URb+1` = dim1 offset and `URb+2` = dim0 offset.
- **RTX 5090** — descriptor-hit `UTMASTG` initially issues at nearly one instruction per cycle, then the
  steady interval is exactly `tile bytes / 32 B/cycle`: 256→8, 1,024→32, 2,048→64, 4,096→128 and 8,192→256
  cycles.  At 64 commands the end-to-end time is ≈`50 + total_bytes/32` cycles for every tile size, with
  tails of 89, 257, 481, 929 and 1825 cycles ([`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md)
  § Tensor-mode S2G).
- **RTX 5090** — a same-GPU `UBLKCP.G.S` control is nearly bit-for-bit identical after descriptor prefetch:
  4-KiB totals run 178/306/562/1074/1586/2098/4146/8242 cycles for 1/2/4/8/12/16/32/64 commands against
  180/308/564/1076/1588/2100/4148/8244 for `UBLKCP.G.S`, both with a 929-cycle saturated tail and a
  128-cycle steady 4-KiB issue interval.
- **Not measured on the sm_120 part**: whether the `_desc` (memdesc=1) store form is emitted from stock PTX.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmastg.md`](../../sm90/instr/utmastg.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/utmastg_test.cu`, sm_90a, CUDA 13.1), § Hand-built SASS reproduction (verified on sm_120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) | mentions `UTMASTG` 9× |
| architecture note | [`sm100/instr/tma_scatter_gather.md`](../../sm100/instr/tma_scatter_gather.md) | mentions `UTMASTG` 5× |
| architecture note | [`sm100/instr/utmastg.md`](../../sm100/instr/utmastg.md) | mentions `UTMASTG` 3× |
| decoder | [`tools/decode_utmastg.py`](../../../tools/decode_utmastg.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_utmaredg.py`](../../../tools/decode_utmaredg.py) | bit-exact decode against real encodings |
| test / probe | [`tests/utmastg_test.cu`](../../../tests/utmastg_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_utmaredg.py`](../../../tests/asm_construct/test_utmaredg.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmastg__UUU` | `0x13b5` | `[/dim] /MODE_utmastg("TILED"):mode [ :URb ] [ :URa ]` |
| `utmastg__UUU_desc` | `0x13b5` | `[/dim] /MODE_utmastg("TILED"):mode [ :URb ] [ :URa ] TMA:desc[ :URe ]` |
| `utmastg_one__UUU` *(ALT)* | `0x13b5` | `[/one] [/dim] /MODE_utmastg("TILED"):mode [ :URb ] [ :URa ]` |
| `utmastg_one__UUU_desc` *(ALT)* | `0x13b5` | `[/one] [/dim] /MODE_utmastg("TILED"):mode [ :URb ] [ :URa ] TMA:desc[ :URe ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_utmastg@TILED) || (mode==`MODE_utmastg@IM2COL)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_utmastg@SCATTER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `64 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_utmastg@TILED) || (mode==`MODE_utmastg@IM2COL)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_utmastg@SCATTER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `SINK` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMASTG` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`utmastg__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:79] | `rndMode` | 3 | `dim` |
| [83:82] | `srcfmt` | 2 | `mode` |
| [39:32] | `Rb` | 8 | `URb` |
| [31:24] | `Ra` | 8 | `URa` |
| [76:76] | `memdesc` | 1 | 0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmastg__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmastg__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmastg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .SCATTER4 can only be used with .2D tensors) |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmastg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .SCATTER4 can only be used with .2D tensors) |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmastg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .SCATTER4 can only be used with .2D tensors) |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmastg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmastg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .SCATTER4 can only be used with .2D tensors) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
