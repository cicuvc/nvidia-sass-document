# UGETNEXTWORKID — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UGETNEXTWORKID` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13ca`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Hardware work-stealing request:** `UGETNEXTWORKID.SELFCAST [URa], [URb]` asks the work
distributor to cancel a not-yet-launched cluster and take over its work items; the 16-byte opaque
handle is written to shared memory at the 16-byte-aligned `[URa]`, completion is signalled through
the mbarrier at `[URb]`, and software decodes the handle with ordinary `LDS.128`, `ISETP`/`LOP3`
and `SHF` ([`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md)
§ `UGETNEXTWORKID`).  PTX `clusterlaunchcontrol.try_cancel`/`query_cancel` are its software side,
and it is the only hardware work-stealing primitive.

2 CLASS in the sm120 dump over opcode `0x13ca` (`ugetnextworkid_` and the `/one` ALT): `cast`[72]
selects SELFCAST (0) / BROADCAST (1), `URa` is 64-bit and `URb` 32-bit, and the two are an
**adjacent pair** fused into the 8-bit `Ra` field by `TABLES_URa_0(URa,URb)`, so `URb = URa + 1`.
Type `INST_TYPE_DECOUPLED_RD_SCBD`, `$VQ_WORKID = 43`, `MIN_WAIT_NEEDED` 6, CS/Trap-only.  The
captured lowering is `ELECT P1, URZ, PT` then `UGETNEXTWORKID.SELFCAST [UR6], [UR7]`
(`Lo64 0x00000000060073ca`, `Hi64 0x000fd80008000000`, `cast=0`).

## Measured behaviour

- **No sm_120-silicon measurement exists** — the mnemonic is absent from the sm_90 dump
  ([`../index.md`](../index.md) § Blackwell-only instructions referenced from these notes) and
  nothing in the repository times it on the RTX 5090.  The closest measured fact is the `sm_100a`
  (CUDA 13.1) resolution of the lowering: the leader-lane `ELECT` issues the async request, the
  response arrives through shared memory plus an mbarrier, and `query_cancel` produced no
  unrecognized instruction because it is pure `LDS.128`/`ISETP`/`LOP3`/`SHF` decode
  ([`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md) § Where UGETNEXTWORKID
  fits in the broader picture).
- **sm_100a** — the request is decoupled with `src_rel_sb` active, so the consumer waits on the
  mbarrier completed by the work distributor, not on a register scoreboard; the `ELECT` +
  leader-lane async dispatch matches `UTCATOMSWS`.
- **sm_100a** — the handle format stays unresolved (an opaque blob parsed by software), and when
  ptxas emits `BROADCAST` is open; neither is promoted here.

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

No note under this mnemonic records a silicon measurement of `UGETNEXTWORKID`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
