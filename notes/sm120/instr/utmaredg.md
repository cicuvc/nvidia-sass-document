# UTMAREDG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMAREDG` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13b6`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Tensor reduction store** — the SASS lowering of PTX `cp.reduce.async.bulk.tensor`: a TMA tensor store (shared::cta →
global) that **atomically reduces** the tile into the destination tensor instead of overwriting it.  Framing is identical
to `UTMASTG` — one elected thread, bulk-async-group completion (`UTMACMDFLUSH` + `DEPBAR.LE`) — plus a `RedOp` modifier.
Opcode `0x13b6`, pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only
(`SHADER_TYPE==CS`).

Operands `UTMAREDG.<dim>[.IM2COL].<op> [URb], [URa] [, desc[URe]]`: `URb` is the shared source plus the tile
**coordinate** block (`Ra_URb`, multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`,
2-register aligned), `desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 = shared source, URb+1 =
coord[1] (dim1), URb+2 = coord[0] (dim0)}** — the same layout as `UTMASTG` and reversed against PTX `{c0, c1}`.  There is
no mbarrier/`URc` and no multicast: a reduction store completes through the bulk group, so it has no consumer barrier.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4, 5–7 INVALID), `im2col` (`fc` [82], 3D/4D/5D only),
**`op` (`Pnz` [89:87], RedOp ADD=0, MIN=1, MAX=2, INC=3, DEC=4, AND=5, OR=6, XOR=7)** and `memdesc` [76].  `op` in the
`Pnz` slot is the only structural difference from `UTMASTG` (in arithmetic ops `Pnz` is a predicate-nonzero output), and
`ISRC_B_SIZE = 64 + {2D:+32…5D:+128}` matches UTMASTG's coordinate payload.  `rd_sb=1` on every case protects the shared
source until the engine has read it, drained by `cp.async.bulk.wait_group.read`; `dst_wr_sb` is always 7.  The sm_120 dump
has four CLASSes on the unchanged opcode (`utmaredg_`, `utmaredg_desc_`, plus ALT `_one_` siblings) with a `mode` operand
`MODE_utmaredg` (TILED/IM2COL) and the `.IM2COL only with .3D, .4D and .5D` condition; no element-type field exists —
that stays in the tensor map.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — [`test_utmaredg.py`](../../../tests/asm_construct/test_utmaredg.py) reproduces
  `UTMAREDG.2D` for all eight RedOps with a UINT32 tensor map and a simple `ELECT P0` + 8 NOPs + `@!P0 BRA` guard: fill
  the shared tile → single `UTMAREDG.2D.<OP> [UR8], [UR16]` → `UTMACMDFLUSH` → `DEPBAR.LE SB0, 0x0` (bulk_group
  completion, **no mbarrier**).  No retry handshake and no special usched are required (plain `?trans1` works, unlike
  `UTMALDG`).
- **RTX 5090** — element-wise semantics verified as `dst[i] = dst[i] <op> src[i]`, with INC/DEC matching the classic
  atomic caps (the same ones `UBLKRED` measured): `INC: (dst < src) ? dst+1 : 0`, `DEC: (dst==0 || dst>src) ? src :
  dst-1` ([`sm90/instr/utmaredg.md`](../../sm90/instr/utmaredg.md) § Hand-built SASS reproduction).
- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — 11 encodings confirmed by `tests/utmaredg_test.cu` and
  [`decode_utmaredg.py`](../../../tools/decode_utmaredg.py) (11/11 PASS); each RedOp step of +1 shifts Hi64 by
  `0x00800000` (`ADD ...08008000` → `MIN ...08808000` → … → `XOR ...0b808000`), and `dim` is Hi64 [81:79].
- **Not measured on the sm_120 part**: the reduction element type/precision (f16/bf16/f32/s32/u32 is likely carried in
  the tensor-map descriptor — no type field was observed) and whether the `_desc` form is emitted from stock PTX.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmaredg.md`](../../sm90/instr/utmaredg.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/utmaredg_test.cu`, sm_90a, CUDA 13.1), § Hand-built SASS reproduction (verified on sm_120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/utmaredg.md`](../../sm100/instr/utmaredg.md) | mentions `UTMAREDG` 3× |
| architecture note | [`sm103/instr/utmaredg.md`](../../sm103/instr/utmaredg.md) | mentions `UTMAREDG` 3× |
| architecture note | [`sm107/instr/utmaredg.md`](../../sm107/instr/utmaredg.md) | mentions `UTMAREDG` 3× |
| decoder | [`tools/decode_utmaredg.py`](../../../tools/decode_utmaredg.py) | bit-exact decode against real encodings |
| test / probe | [`tests/utmaredg_test.cu`](../../../tests/utmaredg_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmaredg__UUU` | `0x13b6` | `[/dim] /MODE_utmaredg("TILED"):mode [/op] [ :URb ] [ :URa ]` |
| `utmaredg__UUU_desc` | `0x13b6` | `[/dim] /MODE_utmaredg("TILED"):mode [/op] [ :URb ] [ :URa ] TMA:desc[ :URe ]` |
| `utmaredg_one__UUU` *(ALT)* | `0x13b6` | `[/one] [/dim] /MODE_utmaredg("TILED"):mode [/op] [ :URb ] [ :URa ]` |
| `utmaredg_one__UUU_desc` *(ALT)* | `0x13b6` | `[/one] [/dim] /MODE_utmaredg("TILED"):mode [/op] [ :URb ] [ :URa ] TMA:desc[ :URe ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64 + (((dim==`TENSORDIM@"2D"))*32 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `64 + (((dim==`TENSORDIM@"2D"))*32 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `SINK` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMAREDG` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`utmaredg__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:79] | `rndMode` | 3 | `dim` |
| [82:82] | `memdesc` | 1 | `mode` |
| [89:87] | `Pp` | 3 | `op` |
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
| `utmaredg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaredg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaredg__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmaredg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaredg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaredg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmaredg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaredg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaredg_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |
| `utmaredg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaredg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaredg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaredg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaredg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL can only be used with .3D, .4D and .5D tensors) |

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
