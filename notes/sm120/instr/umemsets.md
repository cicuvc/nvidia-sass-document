# UMEMSETS — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UMEMSETS` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13cb`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Bulk shared-memory zero-fill (PTX `st.bulk`):** `UMEMSETS.64 [URa + URa_offset], URb, URc`
zeroes the shared region starting at the uniform address `URa + URa_offset` for `URc * 8` bytes;
`URb` must be **`URZ`** — the dump's `ZeroUniformRegister` operand, `0xff` in the 8-bit field,
which is what pins the fill value at zero
([`sm100/instr/umemsets.md`](../../sm100/instr/umemsets.md) § Semantics, § Bit layout).

1 CLASS in the sm120 dump (`umemsets_`, opcode `0x13cb`).  `ISRC_B_SIZE` is 64, `ISRC_A_SIZE`
and `ISRC_C_SIZE` are 32, the type is `INST_TYPE_DECOUPLED_RD_SCBD` and the queue is `$VQ_AGU` —
the AGU unordered queue shared with global stores and atomics, not TMA or the TC queue.
`MIN_WAIT_NEEDED` is 1, `dst_wr_sb` is fixed 7 and `src_rel_sb` is active, i.e. a read scoreboard
is released once the memory-set has completed rather than a register result; the dump restricts
it to CS/Trap shaders.

ptxas emits it for `st.bulk.shared::cta [dst], n, 0` as `UMEMSETS.64 [UR5], URZ, UR4`, preceded
by `USHF.R.U32.HI UR4, URZ, 0x3, UR4` to compute `n>>3` (sm_100a, CUDA 13.3 capture,
[`sm100/instr/umemsets.md`](../../sm100/instr/umemsets.md) § Verified encoding).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — queueing 1, 2, 4, 8 or 16 full-64-KiB `UMEMSETS` operations and
  then executing `ACQSHMINIT` added only one issue cycle; at 32 operations the `UMEMSETS` stream
  back-pressured for about 15.4K cycles while `ACQSHMINIT` still added one, so the companion
  instruction does not drain the ordinary `$VQ_AGU` `UMEMSETS` queue
  ([`sm100/instr/acqshminit.md`](../../sm100/instr/acqshminit.md) § Device observations).
- **RTX 5090** — `UMEMSETS` followed by `ACQSHMINIT` in the same warp correctly leaves the
  initialized range zero, but an immediate same-warp `LDS` already observed zero **without**
  `ACQSHMINIT`, so no wait is needed for that ordering in the probed case.
- **No fill-rate or completion-latency measurement exists** on any host; the numbers above time
  the AGU queue and its back-pressure, not the zero-fill itself, and the sm120 note records no
  latency row for the opcode.

## sm_90 ↔ sm_120

`UMEMSETS` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/acqshminit.md`](../../sm100/instr/acqshminit.md) | mentions `UMEMSETS` 11× |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `UMEMSETS` 4× |
| architecture note | [`sm100/instr/umemsets.md`](../../sm100/instr/umemsets.md) | mentions `UMEMSETS` 4× |
| test / probe | [`tests/asm_construct/test_acqshminit.py`](../../../tests/asm_construct/test_acqshminit.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `umemsets_` | `0x13cb` | `[/sz] [ :URa + *:URa_offset ] ZeroUniformRegister:URb :URc` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UMEMSETS` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`umemsets_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [31:24] | `Ra` | 8 | `URa` |
| [63:40] | `Ra_offset` | 24 | `URa_offset` |
| [39:32] | `Rb` | 8 | `URb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `umemsets_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `umemsets_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `umemsets_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `umemsets_` | `MISALIGNED_REG_ERROR` | Uniform register URb is misaligned |
| `umemsets_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URb |
| `umemsets_` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `umemsets_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `umemsets_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UMEMSETS`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
