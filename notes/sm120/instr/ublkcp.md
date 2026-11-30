# UBLKCP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UBLKCP` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13ba`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Non-tensor bulk copy** — the SASS lowering of PTX `cp.async.bulk`: a byte-contiguous copy run by the TMA engine
between global and shared memory (`UTMALDG`/`UTMASTG` are the tensor-tile counterparts).  Opcode `0x13ba`, pipe
`udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UBLKCP.<dst>.<src>[.mods] [URb], [URa], URc [, desc[URe]]`: `URb` destination address (64-bit pair),
`URa` source (`Sa`; 64-bit global pair when `src==G`, else 32-bit shared), `URc` the **copy size in 16-byte units**,
`desc[URe]` the optional memory descriptor.  Direction bits `dst` [73] / `src` [74] (`G`=0, `S`=1) are constrained —
`S.G` load, `G.S` store, `S.G.MULTICAST` cluster multicast, `S`/`S` rejected — alongside `multicast` [75], `memdesc`
[76], `mem` [80:77] (`sem`/`sco`), `sp2` [82:81] and `seq` [83].

Completion is out-of-band: mbarrier tx-count (load) or the bulk-async group `UTMACMDFLUSH` + `DEPBAR.LE` (store), so
`dst_wr_sb` is always 7 (`IDEST_SIZE=0`, no GPR result) while `rd_sb` protects the source uniform registers until the
engine has read them.  The sm_120 dump has four CLASSes on this one opcode — `ublkcp_`, `ublkcp_desc_`, plus the ALT
`ublkcp_one_`/`ublkcp_desc_one_` adding a `/one` operand — and, against sm_90, adds a `BYTE_MASK` bit [84]
(`.DST_G_BYTE_MASK` requires global destination + shared source) and routes `mem` [80:77] through `TABLES_mem_6`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `URc` is the **size, not an mbarrier**: `URc=1` copies 16 bytes, `URc=2` copies 32,
  `URc=0x10` copies 256 (size = `URc × 16`); the load-direction mbarrier is implicit, armed by the preceding
  `SYNCS.ARRIVE.TRANS64` expect_tx ([`sm90/instr/ublkcp.md`](../../sm90/instr/ublkcp.md) § Semantics, "Correction (sm_120, CUDA 13.0)").
- **RTX 5090** — the completion mbarrier rides in the **high word of the `URb` pair** (`URb` = shared destination,
  `URb+1` = mbarrier); a "clean" `{dest, 0}` pair copies the data but completes an uninitialized mbarrier at shared
  offset 0, seen as a hang or 715 in cluster mode.  Multicast would pack the CTA mask in `URc` high bits,
  `URc = (ctaMask << 16) | (bytes/16)` — `mask 0x3` with 512 bytes gives `URc = 0x30020`.
- **RTX 5090** — warp-collective, not elected-thread: whole warp and `@!P1` (31 threads) both land the copy and
  complete the mbarrier, while `@P1` (elected thread only) **hangs** with no completion.
- **RTX 5090** — `.MULTICAST` does **not** work on this part: `UBLKCP.S.G.MULTICAST` faults
  `CUDA_ERROR_ILLEGAL_INSTRUCTION (715)` in every issue mode (whole-warp / elected-only / non-elected), while plain
  `UBLKCP.S.G` works single-CTA and in a 2-CTA cluster launch
  ([`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)); ptxas emits no sm_120 `.multicast::cluster` lowering.
- **RTX 5090 (CUDA 13.0 / driver 580.65, block 32 and block 1)** — the hand-built 512 B `UBLKCP.S.G` + `try_wait`
  flow of [`test_ublkcp.py`](../../../tests/asm_construct/test_ublkcp.py) isolated three requirements: 8 NOPs between
  `ELECT P0` and the `@!P0 BRA` (a stale `P0=false` otherwise makes the elected thread skip the copy); never reuse
  `UR4/UR5` (the `SLOT_DEFAULT_CDESC` pair) for the mbarrier-init computation (init-garbage descriptors give a flaky
  `CUDA_ERROR_LAUNCH_FAILED` 719); and the `SYNCS.PHASECHK.TRANS64.TRYWAIT` spin must branch back on the PHASECHK's
  **own** predicate — a derived-predicate back-edge never completes the phase, even after `0x2000000` iterations.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `ublkcp_desc_one_`, `ublkcp_one_`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ublkcp.md`](../../sm90/instr/ublkcp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/ublkcp_test.cu`, sm_90a, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm90/arch/tma_mbarrier.md`](../../sm90/arch/tma_mbarrier.md) | mentions `UBLKCP` 14× |
| architecture note | [`sm100/instr/fabric.md`](../../sm100/instr/fabric.md) | mentions `UBLKCP` 11× |
| architecture note | [`sm100/instr/utchmma.md`](../../sm100/instr/utchmma.md) | mentions `UBLKCP` 8× |
| decoder | [`tools/decode_ublkcp.py`](../../../tools/decode_ublkcp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_ublkcp_hgmma_interaction.py`](../../../tests/asm_construct/probe_ublkcp_hgmma_interaction.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_multistream.py`](../../../tests/asm_construct/probe_ublkcp_multistream.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_outstanding.py`](../../../tests/asm_construct/probe_ublkcp_outstanding.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_shared_service.py`](../../../tests/asm_construct/probe_ublkcp_shared_service.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ublkcp_` | `0x13ba` | `[/dst] [/src] /MULTICAST("nomulticast"):multicast /BYTE_MASK("nobyte_mask"):byte_mask /SP2("nosp2"):sp2 /SEQ("noseq"):seq /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc` |
| `ublkcp_desc_` | `0x13ba` | `[/dst] [/src] /MULTICAST("nomulticast"):multicast /BYTE_MASK("nobyte_mask"):byte_mask /SP2("nosp2"):sp2 /SEQ("noseq"):seq /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `ublkcp_desc_one_` *(ALT)* | `0x13ba` | `[/one] [/dst] [/src] /MULTICAST("nomulticast"):multicast /BYTE_MASK("nobyte_mask"):byte_mask /SP2("nosp2"):sp2 /SEQ("noseq"):seq /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc TMA:desc[ :URe ]` |
| `ublkcp_one_` *(ALT)* | `0x13ba` | `[/one] [/dst] [/src] /MULTICAST("nomulticast"):multicast /BYTE_MASK("nobyte_mask"):byte_mask /SP2("nosp2"):sp2 /SEQ("noseq"):seq /SEM_ublkcp("WEAK"):sem /SCO("nosco"):sco [ :URb ] [ :URa ] :URc` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32 + ((src==`DST@G))*32` |
| `ILABEL_URb_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `32` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `32 + ((src==`DST@G))*32` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UBLKCP` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`ublkcp_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `dst` |
| [74:74] | `watch` | 1 | `src` |
| [75:75] | `sz` | 1 | `multicast` |
| [84:84] | `clear` | 1 | `byte_mask` |
| [82:81] | `iswzC` | 2 | `sp2` |
| [83:83] | `nottid0` | 1 | `seq` |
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
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkcp_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkcp_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkcp_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkcp_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkcp_` | `OOR_REG_ERROR` | Register is out of range |
| `ublkcp_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: With .DST_G_BYTE_MASK, source must be shared and destination must be global) |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkcp_desc_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkcp_desc_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkcp_desc_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkcp_desc_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkcp_desc_` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkcp_desc_` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkcp_desc_` | `OOR_REG_ERROR` | Register is out of range |
| `ublkcp_desc_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: With .DST_G_BYTE_MASK, source must be shared and destination must be global) |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkcp_desc_one_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkcp_desc_one_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkcp_desc_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkcp_desc_one_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkcp_desc_one_` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkcp_desc_one_` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkcp_desc_one_` | `OOR_REG_ERROR` | Register is out of range |
| `ublkcp_desc_one_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Memory descriptor variant cannot specify both .src and .dst as .S) |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_desc_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: With .DST_G_BYTE_MASK, source must be shared and destination must be global) |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkcp_one_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ublkcp_one_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `ublkcp_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkcp_one_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, 0 |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, 0 |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkcp_one_` | `OOR_REG_ERROR` | Register is out of range |
| `ublkcp_one_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Source and destination can't both be global) |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ublkcp_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: With .DST_G_BYTE_MASK, source must be shared and destination must be global) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `Verified empirically on the RTX 5090`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
