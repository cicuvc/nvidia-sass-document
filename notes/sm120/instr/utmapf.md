# UTMAPF — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMAPF` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13b8`, `0x15b8`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Tensor prefetch** — the SASS lowering of PTX `cp.async.bulk.prefetch.tensor`: a non-blocking prefetch of a tensor tile
from global memory into **L2** through the same 128-byte tensor-map descriptor mechanism as `UTMALDG`, but with no
shared-memory destination and no mbarrier — it only warms the cache.  Opcode `0x15b8` (plain `.tile`) / `0x13b8` (with a
printed `URc`, i.e. `.IM2COL`), pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35),
compute-only (`SHADER_TYPE==CS`).

Operands `UTMAPF.L2.<dim>[.IM2COL] [URb], [URa] [, URc] [, desc[URe]]`: `URb` is the tile **coordinate** block (`Ra_URb`,
multi-reg sized by `dim`), `URa` the 64-bit tensor-map descriptor pointer (`Sa`, 2-register aligned), `URc` the extra
im2col-offset operand (0x13b8 form only), `desc[URe]` the optional memory descriptor.  `.L2` is mandatory in print with
**no encoding field** (`L2ONLY` has a single value); `dim` is `rndMode` [81:79] (TENSORDIM 1D=0…5D=4), `im2col` is `fc`
[82] (`IM2COLONLY`, 3D/4D/5D only — that is what switches the opcode to 0x13b8), `memdesc` [76].  There is no `sz`[75]
multicast field: a prefetch never multicasts.

The coordinate payload is `ISRC_B_SIZE = 32 + {2D:+32…5D:+128}` — base **32**, smaller than `UTMALDG`'s 96 and
`UTMASTG`'s 64, because a prefetch needs no shared-destination register, only coordinates.  `dst_wr_sb` is always 7
(`IDEST_SIZE=0`) and the observed `rd_sb=0` claims no read scoreboard either: there is no shared source to protect and
no completion to await.  ptxas emits it unconditionally from all threads — no `ELECT` gating, unlike the data-moving TMA
ops.  The sm_120 dump carries eight CLASSes (`utmapf_URc__UUU` 0x13b8 and `utmapf__UUU` 0x15b8, each with a `_desc` and
an ALT `_one_` sibling); the plain forms force `mode == TILED`, the `URc` forms also accept `.GATHER4`, and `.GATHER4 can
only be used with .2D tensors`.

## Measured behaviour

No mnemonic-specific measurement exists for `UTMAPF` on either part: the sm_90 note records cuobjdump/ptxas vectors only
and lists its probe as "not recorded in this note" ([`sm90/instr/utmapf.md`](../../sm90/instr/utmapf.md) § Evidence).

- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — six encodings confirmed by `tests/utmapf_test.cu` and
  [`decode_utmapf.py`](../../../tools/decode_utmapf.py) (6/6 PASS); `dim` is Hi64 [81:79], `.IM2COL` sets [82]
  (3D+IM2COL Hi64 = `0x...050004`) and the opcode switches to 0x13b8.
- **RTX 5090 (GB202, sm_120)** — the closest measured fact is the descriptor path it shares: the hand-built `UTMALDG.2D`
  reproduction runs end-to-end on this part, so a global-memory 128-byte tensor map plus a reversed coordinate block is a
  working input to the TMA engine ([`sm90/instr/utmaldg.md`](../../sm90/instr/utmaldg.md) § Hand-built SASS reproduction);
  its probe line is the RTX 5090 run recorded in [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md).  The
  prefetch itself was never issued on silicon, so "fire-and-forget into L2" and the `rd_sb=0` no-completion reading stay
  spec-grounded only.
- **Not measured on the sm_120 part**: `.L2::cache_hint` (whether the policy adds a field or another operand) and the additional load modes — only `.tile` and `.im2col` were ever assembled.

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **8** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmapf.md`](../../sm90/instr/utmapf.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/utmapf_test.cu`, sm_90a, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/utmapf.md`](../../sm100/instr/utmapf.md) | mentions `UTMAPF` 3× |
| architecture note | [`sm103/instr/utmapf.md`](../../sm103/instr/utmapf.md) | mentions `UTMAPF` 3× |
| architecture note | [`sm107/instr/utmapf.md`](../../sm107/instr/utmapf.md) | mentions `UTMAPF` 2× |
| decoder | [`tools/decode_utmapf.py`](../../../tools/decode_utmapf.py) | bit-exact decode against real encodings |
| test / probe | [`tests/utmapf_test.cu`](../../../tests/utmapf_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmapf_URc__UUU` | `0x13b8` | `[/cache] [/dim] [/mode] [ :URb ] [ :URa ] :URc` |
| `utmapf_URc__UUU_desc` | `0x13b8` | `[/cache] [/dim] [/mode] [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `utmapf_URc_one__UUU` *(ALT)* | `0x13b8` | `[/one] [/cache] [/dim] [/mode] [ :URb ] [ :URa ] :URc` |
| `utmapf_URc_one__UUU_desc` *(ALT)* | `0x13b8` | `[/one] [/cache] [/dim] [/mode] [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `utmapf__UUU` | `0x15b8` | `[/cache] [/dim] /MODE_TILED_GATHER4("TILED"):mode [ :URb ] [ :URa ]` |
| `utmapf__UUU_desc` | `0x15b8` | `[/cache] [/dim] /MODE_TILED_GATHER4("TILED"):mode [ :URb ] [ :URa ] TMA:desc[ :URe ]` |
| `utmapf_one__UUU` *(ALT)* | `0x15b8` | `[/one] [/cache] [/dim] /MODE_TILED_GATHER4("TILED"):mode [ :URb ] [ :URa ]` |
| `utmapf_one__UUU_desc` *(ALT)* | `0x15b8` | `[/one] [/cache] [/dim] /MODE_TILED_GATHER4("TILED"):mode [ :URb ] [ :URa ] TMA:desc[ :URe ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `32 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@TILED)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)`, `32 + (((dim==`TENSORDIM@"2D"))*32 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ILABEL_URc_SIZE` | `32` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `32 + ((((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@TILED)))*32 + (((dim==`TENSORDIM@"2D")) && ((mode==`MODE_TILED_GATHER4@GATHER4)))*128 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)`, `32 + (((dim==`TENSORDIM@"2D"))*32 + ((dim==`TENSORDIM@"3D"))*64 + ((dim==`TENSORDIM@"4D"))*96 + ((dim==`TENSORDIM@"5D"))*128)` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `SINK` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMAPF`, ``SIDL_NAMES@UTMAPF_URc` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`utmapf_URc__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:79] | `rndMode` | 3 | `dim` |
| [84:82] | `mode` | 3 | `mode` |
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
| `utmapf_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_URc__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmapf_URc__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmapf_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmapf_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmapf_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmapf_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmapf_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmapf_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_URc_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_URc_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .IM2COL/.W128/.W can only be used with .3D, .4D and .5D tensors) |
| `utmapf__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmapf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmapf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmapf_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |
| `utmapf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmapf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dim field value |
| `utmapf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `utmapf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU_desc` | `OOR_REG_ERROR` | Register is out of range |
| `utmapf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `utmapf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .GATHER4 can only be used with .2D tensors) |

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
