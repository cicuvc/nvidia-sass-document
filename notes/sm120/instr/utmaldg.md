# UTMALDG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMALDG` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13b4`, `0x15b4`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Tensor load** — the SASS lowering of PTX `cp.async.bulk.tensor…` in the load direction (global → shared::cluster): one
elected thread launches an asynchronous 1D–5D tensor-tile copy driven by a 128-byte tensor-map descriptor, and the copy
engine decrements an mbarrier's transaction (byte) count as data lands (`complete_tx::bytes`).  Opcode `0x15b4` (plain
`.tile`, no `URc`) / `0x13b4` (with a printed `URc`, i.e. im2col and/or multicast), pipe `udp_pipe`,
`INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UTMALDG.<dim>[.mods] [URb], [URa] [, URc] [, desc[URe]]`: `URb` is the shared destination **plus the mbarrier
address plus the coordinate block** (`Ra_URb`, sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`,
2-register aligned), `URc` the mbarrier address (tx-count) or the cluster CTA mask for multicast (0x13b4 only),
`desc[URe]` the optional memory descriptor.  For 2D the block is **{URb+0 = dst smem, URb+1 = mbarrier address, URb+2 =
coord[1] (dim1), URb+3 = coord[0] (dim0)}** — the mbarrier rides *inside* the coordinate block and the order is reversed
against the PTX `{c0, c1}` operand.

Modifier fields: `dim` (`rndMode` [81:79], TENSORDIM 1D=0…5D=4), `im2col` (`fc` [82], 3D/4D/5D only), `multicast`
(`sz` [75], 0x13b4 only), `memdesc` [76]; `ISRC_B_SIZE = 96 + {2D:+32…5D:+128}`.  `rd_sb=1` protects the
descriptor/coordinate uniform registers from a later writer until the engine consumes them, `dst_wr_sb` is always 7
because completion is the mbarrier tx-count rather than a write scoreboard, and `stall=12` with `bit4=0` (yield) means
the elected thread fires the copy and does not wait.  The sm_120 dump has eight CLASSes (0x15b4 and 0x13b4, each with
`_desc` and ALT `_one_` siblings), adds a `/ONLY1CTA("1CTA"):cluster_sz` operand, and its `mode` enum admits `.W`/`.W128`
beside `.IM2COL` — so the `URc` form requires at least one of im2col/W/W128/multicast.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the hand-built `UTMALDG.2D` flow of
  [`test_utmaldg.py`](../../../tests/asm_construct/test_utmaldg.py) reproduces the load end-to-end (global-map
  descriptor, `ELECT P0` + 8 NOPs + `@!P0 BRA`, expect_tx, `PHASECHK` spin); leaving the mbar slot 0 makes completion
  target barrier@0 and the phase never completes, and `?WAIT12_END_GROUP` usched is **required** (`?WAIT5` faults 719
  with an otherwise identical encoding) while the ptxas retry handshake is not.  Coords `{0,0}` and `{0,8}` confirm
  `URb+2` = dim1 offset, `URb+3` = dim0 offset ([`sm90/instr/utmaldg.md`](../../sm90/instr/utmaldg.md) § Hand-built SASS reproduction).
- **RTX 5090** — `[URa]` is a **direct 64-bit GPU pointer** to the 128-byte descriptor, accepted in any address space:
  `LDCU.64 UR4, c[0x0][0x348]` (grid-constant) and `c[0x0][0x380]` (plain global pointer) give identical SASS, and a
  readback confirmed descriptor bytes 0-7 = the host `CUtensorMap` `d_src` pointer ([`../encoding-addressing.md`](../encoding-addressing.md) § UTMALDG / TMA: direct GPU pointer).
- **H800 (sm_90 silicon)** — descriptor-hit issue is a fixed **12 cycles/request**; a same-address descriptor-cache hit
  measures **319** cycles against **577** for a fresh address (≈258 saved), and `UTMACCTL.IV` then reuse measures **539**
  ([`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) § Descriptor-cache hit/miss).
- **Not measured on the sm_120 part**: the 3D–5D coordinate-block packing — only the 2D layout was exercised.

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **8** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmaldg.md`](../../sm90/instr/utmaldg.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/utmaldg_test.cu`, sm_90a, CUDA 13.1), § Hand-built SASS reproduction (verified on sm_120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) | mentions `UTMALDG` 10× |
| architecture note | [`sm100/instr/tma_scatter_gather.md`](../../sm100/instr/tma_scatter_gather.md) | mentions `UTMALDG` 5× |
| architecture note | [`sm100/instr/utmaldg.md`](../../sm100/instr/utmaldg.md) | mentions `UTMALDG` 3× |
| decoder | [`tools/decode_utmaldg.py`](../../../tools/decode_utmaldg.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_utmapf.py`](../../../tools/decode_utmapf.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_utmaldg.py`](../../../tests/asm_construct/test_utmaldg.py) | exercises the instruction (presence only) |
| test / probe | [`tests/utmaldg_test.cu`](../../../tests/utmaldg_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tmap_helper.py`](../../../tests/asm_construct/test_tmap_helper.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_utmacctl.py`](../../../tests/asm_construct/test_utmacctl.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmaldg_URc__UUU` | `0x13b4` | `[/dim] /MODE_TILED_IM2COL_W_GATHER4("TILED"):mode /MULTICAST("nomulticast"):multicast /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] :URc` |
| `utmaldg_URc__UUU_desc` | `0x13b4` | `[/dim] /MODE_TILED_IM2COL_W_GATHER4("TILED"):mode /MULTICAST("nomulticast"):multicast /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `utmaldg_URc_one__UUU` *(ALT)* | `0x13b4` | `[/one] [/dim] /MODE_TILED_IM2COL_W_GATHER4("TILED"):mode /MULTICAST("nomulticast"):multicast /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] :URc` |
| `utmaldg_URc_one__UUU_desc` *(ALT)* | `0x13b4` | `[/one] [/dim] /MODE_TILED_IM2COL_W_GATHER4("TILED"):mode /MULTICAST("nomulticast"):multicast /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `utmaldg__UUU` | `0x15b4` | `[/dim] /MODE_TILED_GATHER4("TILED"):mode /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ]` |
| `utmaldg__UUU_desc` | `0x15b4` | `[/dim] /MODE_TILED_GATHER4("TILED"):mode /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] TMA:desc[ :URe ]` |
| `utmaldg_one__UUU` *(ALT)* | `0x15b4` | `[/one] [/dim] /MODE_TILED_GATHER4("TILED"):mode /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ]` |
| `utmaldg_one__UUU_desc` *(ALT)* | `0x15b4` | `[/one] [/dim] /MODE_TILED_GATHER4("TILED"):mode /ONLY1CTA("1CTA"):cluster_sz [ :URb ] [ :URa ] TMA:desc[ :URe ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `96 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@TILED)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)`, `96 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_IM2COL_W_GATHER4@TILED) || (mode==`MODE_TILED_IM2COL_W_GATHER4@IM2COL) || (mode==`MODE_TILED_IM2COL_W_GATHER4@W)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_IM2COL_W_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ILABEL_URc_SIZE` | `32` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `96 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@TILED)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)`, `96 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_IM2COL_W_GATHER4@TILED) || (mode==`MODE_TILED_IM2COL_W_GATHER4@IM2COL) || (mode==`MODE_TILED_IM2COL_W_GATHER4@W)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_IM2COL_W_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `SINK` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMALDG`, ``SIDL_NAMES@UTMALDG_URc` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`utmaldg_URc__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:79] | `rndMode` | 3 | `dim` |
| [84:82] | `mode` | 3 | `mode` |
| [75:75] | `sz` | 1 | `multicast` |
| [85:85] | `ignoreKill` | 1 | `cluster_sz` |
| [39:32] | `Rb` | 8 | `URb` |
| [31:24] | `Ra` | 8 | `URa` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [76:76] | `memdesc` | 1 | 0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: One of .IM2COL/.W128/.W or .MULTICAST need to be specified with URc) |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cluster_sz field value |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmaldg_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmaldg_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |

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
