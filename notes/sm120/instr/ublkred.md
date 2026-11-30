# UBLKRED — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UBLKRED` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13bb`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Non-tensor bulk reduction** — SASS's lowering of PTX `cp.reduce.async.bulk`: an element-wise atomic reduction of a
byte-contiguous shared buffer into a destination, the non-tensor sibling of `UTMAREDG`.  Opcode `0x13bb`, pipe
`udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).
Two destination modes: `.G.S` (global ← shared::cta), completed by the bulk-async group (`UTMACMDFLUSH` +
`DEPBAR.LE`), and `.S.S` (shared::cluster ← shared::cta), completed by an mbarrier tx-count with `URc` = mbarrier.

Operands `UBLKRED.<dst>.S.<op>[.<type>] [URb], [URa], URc [, desc[URe]]`: `URb` destination, `URa` the **shared**
source (32-bit, `ISRC_A_SIZE=32`), `URc` the size in 16-byte units on `.G.S`, `desc[URe]` the optional cache-policy
descriptor.  The op is `op` [89:87] — ADD=0, MIN=1, MAX=2, INC=3, DEC=4, AND=5, OR=6, XOR=7 — and the element type is
`sz` [84:81] — U32=0 (default, unprinted), S32=1, U64=2, S64=3, F16.RN=4, F32.RN=5, F32.FTZ.RN=6, F64.RN=7, BF16.RN=8
(9–15 INVALID) — carried explicitly because, unlike `UTMAREDG`, there is no tensor map to hold it.  Legality mirrors the
PTX redOp×type matrix: `.dst==S` limits the type to U32/S32/U64; `S`+`U64` forces ADD; S32/U64 forbid INC/DEC; S64
allows only MIN/MAX; F16.RN/BF16.RN allow only ADD/MIN/MAX; F32.RN/F32.FTZ.RN/F64.RN allow only ADD.

`rd_sb=1` on `.G.S` protects the shared source (WAR) until the engine reads it, drained by `wait_group.read`
(`DEPBAR.LE`); `.S.S` runs `rd_sb=0` with tx-count completion plus single-thread `ELECT` framing, like a load;
`dst_wr_sb` is always 7.  The sm_120 dump has four CLASSes on this opcode (`ublkred_`, `ublkred_desc_`, plus ALT
`ublkred_one_`/`ublkred_desc_one_` adding `/one`), splits `sem`/`sco` into `SEM_ublkcp` + `SCO`, routes `mem` [80:77]
through `TABLES_mem_6`, and moves the operand fields to `Rb` [39:32], `Ra` [31:24] and `Ra_URc` [71:64].

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 13.0 / driver 580.65, block=1)** — all eight U32 redOps verified element-wise with a
  hand-written `UBLKRED.G.S.<OP> [UR8], [UR10], UR11` (shared fill via STS at 0x800, pre-initialized global
  destination, `UTMACMDFLUSH` + `DEPBAR.LE SB0,0` completion), giving `dst[i] = dst[i] <redOp> src[i]`: `ADD`
  `0x20+0x10→0x30`, `MIN`/`MAX` standard, `0x20&0x30=0x20`, `0x20|0x30=0x30`, `0x20^0x30=0x10` for AND/OR/XOR ([`test_ublkred.py`](../../../tests/asm_construct/test_ublkred.py)).
- **RTX 5090** — **INC** takes the source element as cap, classic atomic-inc `dst = (dst < src) ? dst + 1 : 0` (both
  `dst==src` and `dst>src` give 0); **DEC** mirrors it: `dst = (dst == 0 || dst > src) ? src : dst - 1` — both match
  PTX's "result in the range [0..x] where x is the source value".
- **RTX 5090** — the size operand is in **16-byte units, not bytes**: `URc=1` reduces 16 bytes (4 U32), `URc=2`
  reduces 32 bytes (8 U32) ([`sm90/instr/ublkred.md`](../../sm90/instr/ublkred.md) § S2G semantics).
- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — 17 encodings confirmed by `tests/ublkred_test.cu` and
  [`decode_ublkred.py`](../../../tools/decode_ublkred.py) (17/17 PASS), covering every redOp and type suffix plus one
  `.S.S` form.  ptxas's own sm_120 lowering brackets the op as `@P0 ELECT P1` →
  `UBLKRED.G.S.ADD [UR8], [UR5], UR4 &rd=0x2` → a retry handshake → `UTMACMDFLUSH &rd=0x0` →
  `DEPBAR.LE SB0, 0x0`; the hand-built form skips the handshake and works identically.
- **Not measured on the sm_120 part**: `F32.FTZ.RN` (sz=6 — no PTX qualifier was found that emits it) and the `.S.S`
  cluster-reduce completion detail.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `ublkred_desc_one_`, `ublkred_one_`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ublkred.md`](../../sm90/instr/ublkred.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/ublkred_test.cu`, sm_90a, CUDA 13.1), § S2G semantics (hand-built SASS, verified on sm_120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/fabric.md`](../../sm100/instr/fabric.md) | mentions `UBLKRED` 6× |
| architecture note | [`sm100/instr/ublkred.md`](../../sm100/instr/ublkred.md) | mentions `UBLKRED` 3× |
| architecture note | [`sm103/instr/ublkred.md`](../../sm103/instr/ublkred.md) | mentions `UBLKRED` 3× |
| decoder | [`tools/decode_ublkred.py`](../../../tools/decode_ublkred.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ublkred.py`](../../../tests/asm_construct/test_ublkred.py) | exercises the instruction (presence only) |
| test / probe | [`tests/ublkred_test.cu`](../../../tests/ublkred_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_utmaredg.py`](../../../tests/asm_construct/test_utmaredg.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ublkred_` | `0x13bb` | `[/dst] [/src] [/op] /SIZE("U32"):sz /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc` |
| `ublkred_desc_` | `0x13bb` | `[/dst] [/src] [/op] /SIZE("U32"):sz /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `ublkred_desc_one_` *(ALT)* | `0x13bb` | `[/one] [/dst] [/src] [/op] /SIZE("U32"):sz /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `ublkred_one_` *(ALT)* | `0x13bb` | `[/one] [/dst] [/src] [/op] /SIZE("U32"):sz /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `32` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UBLKRED` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`ublkred_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `dst` |
| [74:74] | `watch` | 1 | `src` |
| [89:87] | `Pp` | 3 | `op` |
| [84:81] | `sz` | 4 | `sz` |
| [39:32] | `Rb` | 8 | `URb` |
| [31:24] | `Ra` | 8 | `URa` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [76:76] | `memdesc` | 1 | 0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [80:77] | `mem` | 4 | *TABLES_mem_6(sem,sco,0) |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid src field value |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ublkred_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkred_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkred_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkred_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S, .sz is limited to .U32, .S32 and .U64) |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S and .sz is .U64, .op can only be .ADD) |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .U64 or .S32, .op cannot be .INC or .DEC) |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .S64, .op can only be .MIN or .MAX) |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F16.RN or .BF16.RN, .op can only be .MIN, .MAX or .ADD) |
| `ublkred_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F32.RN, .F64.RN or .F32.FTZ.RN, .op can only be .ADD) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid src field value |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ublkred_desc_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkred_desc_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkred_desc_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkred_desc_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkred_desc_` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkred_desc_` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S, .sz is limited to .U32, .S32 and .U64) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S and .sz is .U64, .op can only be .ADD) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .U64 or .S32, .op cannot be .INC or .DEC) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .S64, .op can only be .MIN or .MAX) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F16.RN or .BF16.RN, .op can only be .MIN, .MAX or .ADD) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F32.RN, .F64.RN or .F32.FTZ.RN, .op can only be .ADD) |
| `ublkred_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid src field value |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ublkred_desc_one_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkred_desc_one_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkred_desc_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkred_desc_one_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkred_desc_one_` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkred_desc_one_` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S, .sz is limited to .U32, .S32 and .U64) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S and .sz is .U64, .op can only be .ADD) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .U64 or .S32, .op cannot be .INC or .DEC) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .S64, .op can only be .MIN or .MAX) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F16.RN or .BF16.RN, .op can only be .MIN, .MAX or .ADD) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F32.RN, .F64.RN or .F32.FTZ.RN, .op can only be .ADD) |
| `ublkred_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid src field value |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ublkred_one_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkred_one_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkred_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkred_one_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S, .sz is limited to .U32, .S32 and .U64) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .dst is .S and .sz is .U64, .op can only be .ADD) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .U64 or .S32, .op cannot be .INC or .DEC) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .S64, .op can only be .MIN or .MAX) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F16.RN or .BF16.RN, .op can only be .MIN, .MAX or .ADD) |
| `ublkred_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: When .sz is .F32.RN, .F64.RN or .F32.FTZ.RN, .op can only be .ADD) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `Observed results (RTX 5090`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
