# UTMACCTL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UTMACCTL` — `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x9b9`, `0x19b9`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**TMA descriptor cache control** — manages the coherence of the cached `CUtensorMap` copies in the TMA descriptor
cache, and moves no tile data.  It is the SASS lowering of PTX `fence.proxy.tensormap` on the *acquire* side (→ `.IV`)
and of `prefetch.tensormap` (→ `.PF`); the *release* side becomes a plain `MEMBAR.ALL.GPU` + `ERRBAR`/`CGAERRBAR`
sequence, not a UTMACCTL.  Pipe `udp_pipe`, virtual queue `VQ_TMA_UNORDERED_WR` (35), compute-only (`SHADER_TYPE==CS`).

Two encodings:
- **`0x19b9` (`utmacctl_URa_`)** — a 64-bit uniform-register descriptor address `[URa]` (`ISRC_A_SIZE=64`),
  `INST_TYPE_DECOUPLED_RD_SCBD`, with a `cop` modifier in `fc` [82]: **`.IV`** = 0 (invalidate the cached descriptor
  at `[URa]`), **`.PF`** = 1 (prefetch it into the TMA cache).
- **`0x9b9` (`utmacctl_`)** — operandless, `ivall` in `clear` [83] = `IVALL`; invalidates all cached descriptors.  Its
  `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` ties it into the DEPBAR/branch-unit dependency machinery.  Both opcodes are
  among the shortest in the TMA family (12-bit values, bit [91]=0).

On the sm_120 part the coherent model is **two-level**: `UTMACCTL.IV` invalidates only the SM-local TMA cache, so ptxas
pairs it with the Blackwell-only `CCTL.E.C.LDCU.IV.DEEP [URa]` (L2-side LDCU invalidate) after a
`DEPBAR {5,4,3,2,1,0}`; sm_90 has no CCTL-LDCU form and emits `DEPBAR` + `UTMACCTL.IV` alone.  The sm_120 dump keeps the
same four CLASSes (`utmacctl_`, `utmacctl_URa_`, plus ALT `_one_` siblings) with unchanged opcodes.

## Measured behaviour

- **RTX 5090 (GB202, sm_120, CUDA 12.8 / driver 580, 32 threads)** — a two-phase hand-assembled experiment
  (`UTMALDG.2D` from descriptor **A**, the elected thread rewrites descriptor words 0/1 to **B**, `UTMALDG.2D` again
  from the *same* address) gives the decisive matrix: nothing / membars+`DEPBAR.ALL` / `CCTL.E.C.LDCU.IV.DEEP` alone /
  `UTMACCTL.IV` alone / `UTMACCTL.PF` alone / `UTMACCTL.IVALL` alone all read back **A (stale)**, while
  `CCTL.E.C.LDCU.IV.DEEP` + `UTMACCTL.IV` and the same CCTL + `UTMACCTL.IVALL` both read **B**.  So **both**
  invalidations are required, `.PF` prefetches but never makes a rewritten descriptor visible, and `CCTL …SHALLOW` +
  `UTMACCTL.IV` stays stale ([`sm90/instr/utmacctl.md`](../../sm90/instr/utmacctl.md) § Empirical verification).
- **RTX 5090** — the pair works in either order and even **before** the descriptor write; the membar/ERRBAR/CGAERRBAR/
  DEPBAR prefix is not needed for the cache-refresh effect.  The PTX cross-check agrees: `release`+`acquire` and
  `acquire` alone both refresh, `release` alone and no fences stay stale.  The acquire `.cta/.cluster/.gpu/.sys` scope
  does **not** change the emitted SASS, and the driver already flushes the descriptor cache at kernel boundaries.
- **RTX 5090** — encodings confirmed: `UTMACCTL.IV [UR4]` (`Lo64 0x00000000040079b9`, `Hi64 0x0003e20008000000`) and
  `UTMACCTL.PF [UR4]` (`Hi64 0x0001e40008040000`), with the sm_120 acquire also emitting `CCTL.E.C.LDCU.IV.DEEP [UR4]`
  (`Hi64 0x001e240009c08000`); `decode_utmacctl.py` is 2/2 empirical PASS plus one spec-derived `UTMACCTL.IVALL`
  (0x9b9), which stock PTX never emitted here.
- **Not measured on the sm_120 part**: what triggers the operandless `.IVALL` from user PTX.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `utmacctl_URa_one_`, `utmacctl_one_`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/utmacctl.md`](../../sm90/instr/utmacctl.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (`tests/utmacctl_test.cu`, sm_90a, CUDA 13.1), § Empirical verification (sm_120a, RTX 5090, CUDA 12.8/driver 580) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/utmacctl.md`](../../sm100/instr/utmacctl.md) | mentions `UTMACCTL` 3× |
| architecture note | [`sm103/instr/utmacctl.md`](../../sm103/instr/utmacctl.md) | mentions `UTMACCTL` 3× |
| architecture note | [`sm107/instr/utmacctl.md`](../../sm107/instr/utmacctl.md) | mentions `UTMACCTL` 3× |
| decoder | [`tools/decode_utmacctl.py`](../../../tools/decode_utmacctl.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_utmacctl.py`](../../../tests/asm_construct/test_utmacctl.py) | exercises the instruction (presence only) |
| test / probe | [`tests/utmacctl_test.cu`](../../../tests/utmacctl_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `utmacctl_` | `0x9b9` | `[/ivall]` |
| `utmacctl_URa_` | `0x19b9` | `[/cop] [ :URa ]` |
| `utmacctl_URa_one_` *(ALT)* | `0x19b9` | `[/one] [/cop] [ :URa ]` |
| `utmacctl_one_` *(ALT)* | `0x9b9` | `[/one] [/ivall]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UTMACCTL`, ``SIDL_NAMES@UTMACCTL_URa` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_TMA_UNORDERED_WR` |

## Encoding

Bit map of the first layout (`utmacctl_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [83:83] | `nottid0` | 1 | `ivall` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `utmacctl_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmacctl_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmacctl_URa_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmacctl_URa_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmacctl_URa_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmacctl_URa_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmacctl_URa_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmacctl_URa_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `utmacctl_URa_one_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `utmacctl_URa_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `utmacctl_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `utmacctl_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
