# UBLKPF — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UBLKPF` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13bc`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Non-tensor bulk prefetch** — the SASS lowering of PTX `cp.async.bulk.prefetch`: a byte-contiguous, non-tensor
prefetch of a global range into **L2**, the flat-range counterpart of `UBLKCP` just as `UTMAPF` is the
tensor-tile counterpart of `UTMALDG`.  Non-blocking, fire-and-forget: no shared-memory destination, no mbarrier,
no completion to await.  Opcode `0x13bc`, pipe `udp_pipe`, `INST_TYPE_DECOUPLED_RD_SCBD`, virtual queue
`VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Operands `UBLKPF.L2 [URa], URc [, desc[URe]]`: `URa` the **source** global address (64-bit uniform pair, `Sa`,
2-register aligned), `URc` the size in bytes (32-bit `Ra_URc`; must be a multiple of 16), `desc[URe]` the optional
cache-policy descriptor.  `.L2` has no encoding bit (`L2ONLY`, its only value); `memdesc` [76] selects plain vs
`desc[URe]`, and the PTX `.L2::cache_hint` qualifier is what triggers the descriptor form.  There is no
`dim`/`im2col` and no direction modifier — a prefetch is always global→L2.

`dst_wr_sb` is always 7: the op writes no GPR/UGPR result (`IDEST_SIZE=0`), and the sm_90-side dumps show `rd_sb=0`
as well — unlike `UBLKCP`/`UTMASTG`, which claim rd_sb=1 to protect a real source buffer.  ptxas issues it
unconditionally from all threads (no `ELECT` single-thread gating), unlike the data-moving bulk ops.  The sm_120
dump has four CLASSes on this opcode: `ublkpf__UUU`, `ublkpf__UUU_desc`, and the ALT `ublkpf_one__UUU`/
`ublkpf_one__UUU_desc` adding a `/one` operand; opcode and operand shapes are unchanged from sm_90, and the widths
are `URa` = 64 (`ISRC_A_SIZE=64`), `URc` = 32 (`ISRC_C_SIZE=32`), `URe` = 64 (both `URa`/`URe` carry
`MISALIGNED_REG_ERROR` conditions).

## Measured behaviour

No mnemonic-specific measurement exists for `UBLKPF` on either part: the sm_90 note records cuobjdump/ptxas
vectors only and lists its probe as "not recorded in this note"
([`sm90/instr/ublkpf.md`](../../sm90/instr/ublkpf.md) § Evidence).

- **Toolchain, not silicon (sm_90a, CUDA 13.1)** — two encodings confirmed by `tests/ublkpf_test.cu` and
  `tools/decode_ublkpf.py` (2/2 PASS): plain `UBLKPF.L2 [UR6], UR4` (`Lo64 0x00000000060073bc`, `Hi64
  0x0001e40008000004`) and `UBLKPF.L2 [UR8], UR4, desc[UR6]` (`Lo64 0x00000600080073bc`, `Hi64
  0x0001e40008001004`), where the desc form sets `memdesc` [76] = 1 with `URe` [45:40] = 6.
- **RTX 5090 (GB202, sm_120)** — the closest measured fact is its sibling on the same engine and the same
  `OP_TMA`/`udp_pipe` grouping: plain `UBLKCP.S.G` runs, both single-CTA and in a 2-CTA cluster launch, while the
  `.MULTICAST` bit is rejected with `CUDA_ERROR_ILLEGAL_INSTRUCTION (715)`
  ([`sm90/instr/ublkcp.md`](../../sm90/instr/ublkcp.md) § Issue mode / sm_120 status).  No prefetch was ever
  observed to complete or to be dropped, so the fire-and-forget claim above stays spec-grounded only.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ublkpf.md`](../../sm90/instr/ublkpf.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/ublkpf_test.cu`, sm_90a, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/fabric.md`](../../sm100/instr/fabric.md) | mentions `UBLKPF` 3× |
| architecture note | [`sm100/instr/ublkpf.md`](../../sm100/instr/ublkpf.md) | mentions `UBLKPF` 3× |
| architecture note | [`sm103/instr/ublkpf.md`](../../sm103/instr/ublkpf.md) | mentions `UBLKPF` 3× |
| decoder | [`tools/decode_ublkpf.py`](../../../tools/decode_ublkpf.py) | bit-exact decode against real encodings |
| test / probe | [`tests/ublkpf_test.cu`](../../../tests/ublkpf_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ublkpf__UUU` | `0x13bc` | `[/cache] [ :URa ] :URc` |
| `ublkpf__UUU_desc` | `0x13bc` | `[/cache] [ :URa ] :URc TMA:desc[ :URe ]` |
| `ublkpf_one__UUU` *(ALT)* | `0x13bc` | `[/one] [/cache] [ :URa ] :URc` |
| `ublkpf_one__UUU_desc` *(ALT)* | `0x13bc` | `[/one] [/cache] [ :URa ] :URc TMA:desc[ :URe ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `32` |
| `ILABEL_URe_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_C_SIZE` | `32` |
| `ISRC_E_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UBLKPF` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`ublkpf__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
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
| `ublkpf__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkpf__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkpf__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ublkpf__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkpf__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkpf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkpf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkpf__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ublkpf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkpf__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkpf__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkpf__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkpf_one__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkpf_one__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkpf_one__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ublkpf_one__UUU` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkpf_one__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ublkpf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ublkpf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ublkpf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ublkpf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `ublkpf_one__UUU_desc` | `OOR_REG_ERROR` | Uniform register URe is out of range |
| `ublkpf_one__UUU_desc` | `MISALIGNED_REG_ERROR` | Uniform register URe is misaligned |
| `ublkpf_one__UUU_desc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
