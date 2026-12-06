# UGETNEXTWORKID — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon
**Tier confidence:** high  
**Last verified:** 2026-12
**Probe:** `tests/asm_construct/probe_ugetnextworkid.py` on RTX 5090 (GB202, sm120)
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UGETNEXTWORKID` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13ca`, **2 CLASS**
in the `sm120` dump.  On sm_120 it issues the asynchronous CLC work-stealing request behind
PTX `clusterlaunchcontrol.try_cancel`: a 16-byte response is written to shared memory and
the named mbarrier is completed.  The response is consumed by ordinary shared loads plus
`query_cancel` bit decoding, not by a destination-register scoreboard.

The sm_120 probe captured both outcomes on an RTX 5090: a no-work response is
`(2,0,0,0)`, while a successful cancellation returns an opaque `(word0,0,1,0)`-shaped
handle whose first CTA coordinate is decoded with `query_cancel.get_first_ctaid`.

## Semantics

**Hardware work-stealing request:** `UGETNEXTWORKID.{SELFCAST,BROADCAST} [URa], [URb]`
asks the work distributor for a not-yet-launched cluster.  It writes a 16-byte opaque
response to the 16-byte-aligned shared-memory address in the `URa` pair and completes
16 bytes of transaction count on the mbarrier whose shared-memory address is in `URb`.
Software decodes the response with `LDS.128` plus PTX
`clusterlaunchcontrol.query_cancel`; PTX
`clusterlaunchcontrol.try_cancel.async...b128` lowers to this instruction.

2 CLASS in the sm120 dump over opcode `0x13ca` (`ugetnextworkid_` and the `/one` ALT): `cast`[72]
selects SELFCAST (0) / BROADCAST (1), `URa` is 64-bit and `URb` 32-bit, and the two are an
**adjacent pair** fused into the 8-bit `Ra` field by `TABLES_URa_0(URa,URb)`, so `URb = URa + 1`.
The `/one` alternate is spelled `.ONE` in assembler source; no independent binary field was
found for it on sm120, so `.ONE` currently encodes the same words as the base class.
Type `INST_TYPE_DECOUPLED_RD_SCBD`, `$VQ_WORKID = 43`, `MIN_WAIT_NEEDED` 6, CS/Trap-only.
Despite the scoreboard instruction type, the captured instructions fix `wr=SB7` and `rd=SB7`:
completion is carried by the 16-byte mbarrier transaction, not by a destination register.

cuobjdump prints each `NonZeroUniformRegister` source in brackets:
`UGETNEXTWORKID.SELFCAST [UR4], [UR5]`.  These brackets are ISA operand notation, not GPR
memory addresses.  The assembler accepts the cuobjdump spelling and the equivalent plain
`UR4, UR5` spelling.

The sm_120 lowering map is the reverse of the earlier inference:

| PTX path | captured SASS |
|---|---|
| `try_cancel.async.shared::cta.mbarrier::complete_tx::bytes.b128` | `SELFCAST` |
| the same call with `.multicast::cluster::all` (CUTLASS 4.9 tile scheduler) | `BROADCAST` |

## Measured behaviour

- **RTX 5090 / GB202, sm_120:** the probe first had to arm the destination mbarrier with
  `mbarrier.arrive.expect_tx 16`.  Initializing the barrier without that 16-byte transaction
  expectation never completed the request.  The response storage and barrier must both be in
  shared memory.
- **RTX 5090 / GB202, sm_120:** with one CTA and no pending work, both casts complete with
  response `(2,0,0,0)`; `query_cancel.is_canceled` is false and `get_first_ctaid` is
  `(0,0,0)`.  Replacing the native control with W1, W6, W6EG or W12EG did not change
  that single-CTA no-work result.
- **RTX 5090 / GB202, sm_120:** a 2048-CTA launch crosses the resident-work window and makes
  cancellation succeed.  Every consumed success had handle shape `(x,0,1,0)`; at native
  W12EG the decoded `get_first_ctaid` was `(x,0,0)` for every successful response in both
  SELFCAST and BROADCAST runs, and successful cancellations accounted exactly for the CTAs
  that never launched.
- **RTX 5090 / GB202, sm_120:** W1, W6 and W6EG still produced shape-valid successes on the same
  2048-CTA launch, but changed work admission: many more CTAs were suppressed than the number
  of returned handles, and the fixed-gap forms could occasionally make `get_first_ctaid`
  disagree with handle word 0.  CUTLASS's native multicast lowering uses W6, while this
  probe's no-multicast ptxas capture uses W12EG; both are legal schedules and the
  cancellation-wave count is timing-dependent.  Handle word 0 is not a portable substitute
  for `query_cancel`.
- **RTX 5090 / GB202, sm_120:** the no-multicast PTX form lowered to
  `UGETNEXTWORKID.SELFCAST [UR4], [UR5]`, while CUTLASS's
  `.multicast::cluster::all` form lowered to `UGETNEXTWORKID.BROADCAST [UR4], [UR5]`.
  This mapping is opposite the prior note's unmeasured guess.
- **RTX 5090 / GB202, sm_120:** the captured native SELFCAST instruction with control
  `[7:7:{}:12:1]` was exactly
  `Lo64 0x00000000040073ca`, `Hi64 0x000fd80008000000`; setting `cast` produced
  `Hi64 0x000fd80008000100`.
- **RTX 5090 / GB202, sm_120:** CUTLASS's native multicast form uses W6 with yield=0:
  `Lo64 0x00000000040073ca`, `Hi64 0x000fec0008000100`.  The assembler source
  `[7:7:{}:6:0]` reproduces this word exactly.

## sm_90 ↔ sm_120

`UGETNEXTWORKID` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md) | mentions `UGETNEXTWORKID` 7× |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `UGETNEXTWORKID` 3× |
| architecture note | [`sm103/instr/ugetnextworkid.md`](../../sm103/instr/ugetnextworkid.md) | mentions `UGETNEXTWORKID` 3× |
| decoder | [`tools/decode_ugetnextworkid.py`](../../../tools/decode_ugetnextworkid.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_ugetnextworkid.py`](../../../tests/asm_construct/probe_ugetnextworkid.py) | hand-scheduled controls plus no-work and successful-cancel query paths |
| encoding regression | [`tests/asm_construct/test_ugetnextworkid.py`](../../../tests/asm_construct/test_ugetnextworkid.py) | cuobjdump spelling, cast bit, adjacent-pair rejection and auto scheduling |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ugetnextworkid_` | `0x13ca` | `[/cast] [ NonZeroUniformRegister:URa ] [ NonZeroUniformRegister:URb ]` |
| `ugetnextworkid_one_` *(ALT)* | `0x13ca` | `[/one] [/cast] [ NonZeroUniformRegister:URa ] [ NonZeroUniformRegister:URb ]` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `6` |
| `SIDL_NAME` | ``SIDL_NAMES@UGETNEXTWORKID` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_WORKID` |

## Encoding

Bit map of the first layout (`ugetnextworkid_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | `cast` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |
| [31:24] | `Ra` | 8 | TABLES_URa_0(URa,URb) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URa out of range |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URb out of range |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ugetnextworkid_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ugetnextworkid_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URa |
| `ugetnextworkid_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URb |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ugetnextworkid_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of URa, URb |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URa out of range |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | URb out of range |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ugetnextworkid_one_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ugetnextworkid_one_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URa |
| `ugetnextworkid_one_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URb |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ugetnextworkid_one_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of URa, URb |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `tests/asm_construct/probe_ugetnextworkid.py`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.

- The cast distinction has not been measured for a cluster larger than `1x1x1`.
- The root cause of the W1/W6 cancellation-accounting differences is not isolated; the
  native W12EG and W6 gaps are both verified, but their work-admission timing differs.
- The opaque response's fields beyond `query_cancel.is_canceled` and
  `get_first_ctaid` remain undecoded.
<!-- generated:isa-notes:end -->
