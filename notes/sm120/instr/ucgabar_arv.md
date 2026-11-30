# UCGABAR_ARV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UCGABAR_ARV` — `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x19c7`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

`@UPg UCGABAR_ARV[.SYNCALL]` is the thread-block-cluster (CGA) barrier **arrive**: the
participant posts its arrival on the on-chip `CGABARRIER` resource, updating the arrival
count.  It is a **uniform** op (one action per uniform datapath, guarded by a **uniform
predicate** `UPg`, [14:12] plus the `@!UP` invert at [15]), takes **no register operands**
(every `ISRC_*`/`IDEST_*` is 0) and does **not** block — the blocking half of the rendezvous
is the matching [`ucgabar_wait.md`](ucgabar_wait.md).  Bit [72] is `syncall` → `.SYNCALL`, the
all-participant variant, dump-documented (it did not render under cubin-patch); compute-only,
legal-encoding condition `Can only be used with CS`.

Opcode **0x19c7**, `udp_pipe`, `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`,
`MIN_WAIT_NEEDED=1`.  `UCGABARARV` is **the same opcode and operation under a second
spelling** (ALT CLASS `ucgabararrive_`, [`ucgabararv.md`](ucgabararv.md)); the family note is
[`ucgabar_arv.md`](../../sm90/instr/ucgabar_arv.md).  ARV is both a `CGABAR_WRITERS` and a
`CGABAR_READERS` member, so writer→reader is modelled at **6 cycles**; the sm_90 tables also
list `EXIT` as a `CGABAR_READERS` member (a thread cannot retire with CGA-barrier
participation outstanding), the sm_120 set only the barrier mnemonics
([`sm120_latencies.txt`](../../../sm120_latencies.txt)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the repo's only silicon exercise of the family: a
  hand-assembled `UCGABAR_ARV;` then `UCGABAR_WAIT;` in a 2-CTA cluster kernel
  (`#pragma CLUSTER(2,1,1)`, grid 2 × block 32) guarding a cluster bulk copy executes and the
  launch completes without fault or hang, the downstream mbarrier phase completing with the
  copied data correct ([`ublkcp.md`](../../sm90/instr/ublkcp.md) § Multicast / cluster → Cluster sync; probe [`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)).
- **No latency or throughput measurement** — the family note records no probe line, so the `6 cycles` above is the dump's `CGABARRIER` resource model, not a measured number; the probe issues the pair at stall 5 with no scoreboard claim, and nothing was timed.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ucgabar_arv.md`](../../sm90/instr/ucgabar_arv.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (decoder: `tools/decode_ucgabar.py`) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ucgabar_arv.md`](../../sm100/instr/ucgabar_arv.md) | mentions `UCGABAR_ARV` 2× |
| architecture note | [`sm103/instr/ucgabar_arv.md`](../../sm103/instr/ucgabar_arv.md) | mentions `UCGABAR_ARV` 2× |
| architecture note | [`sm107/instr/ucgabar_arv.md`](../../sm107/instr/ucgabar_arv.md) | mentions `UCGABAR_ARV` 2× |
| decoder | [`tools/decode_ucgabar.py`](../../../tools/decode_ucgabar.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_sm100_ublkcp_multicast.py`](../../../tests/asm_construct/probe_sm100_ublkcp_multicast.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ucgabar_arrive_` | `0x19c7` | `/SYNCALL("nosyncall"):syncall` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` |
| `MASK_INSTR_PREDICATE` | `((syncall == `SYNCALL@SYNCALL))` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UCGABARARV` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_UNORDERED` |

## Encoding

Bit map of the first layout (`ucgabar_arrive_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | `syncall` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ucgabar_arrive_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ucgabar_arrive_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
