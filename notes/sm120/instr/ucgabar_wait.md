# UCGABAR_WAIT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UCGABAR_WAIT` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1dc7`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

`@UPg UCGABAR_WAIT` blocks until the thread-block-cluster (CGA) barrier's arrival condition is satisfied — the rendezvous half of the pair begun by [`ucgabar_arv.md`](ucgabar_arv.md).  No register operands (every `ISRC_*`/`IDEST_*` is 0), no immediate and no target: the only operand field is the **uniform predicate** guard `UPg` ([14:12], plus the `@!UP` invert at [15]).  It is a `CGABAR_READERS` member — it samples the barrier and does not update it.  Compute-only: legal-encoding condition `Can only be used with CS`.

Opcode **0x1dc7**, `udp_pipe`; the sm_120 dump gives `INST_TYPE_COUPLED_MATH` with `MIN_WAIT_NEEDED=0`, i.e. no data scoreboard, unlike `UCGABAR_ARV`.  On the sm_90 dump it is one of four `COUPLED_MATH` outliers that still carry a `VIRTUAL_QUEUE` (`VQ_UNORDERED`) "for synchronization semantics without variable latency" ([`scoreboards.md`](../../sm90/arch/scoreboards.md) § Virtual Queue vs Pipe — the sm_120 extractor does not carry `VIRTUAL_QUEUE`).  A writer→reader true dependency from `UCGABAR_ARV`/`UCGABAR_SET` is modelled at **6 cycles** ([`ucgabar_arv.md`](../../sm90/instr/ucgabar_arv.md) § Latency — the CGABARRIER resource).  `UCGABARWAIT` is **the same opcode and operation under a second spelling** (ALT CLASS `ucgabarwait_`, [`ucgabarwait.md`](ucgabarwait.md)); `cluster_group::barrier_wait(token)` is what lowers to it, so arrive/wait is the CGA-barrier-specific piece of a cluster `.sync()`, which also emits `BAR.*`/`MEMBAR`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the `UCGABAR_WAIT;` that follows `UCGABAR_ARV;` in the repo's 2-CTA cluster probe (grid 2 × block 32, `#pragma CLUSTER(2,1,1)`) is executed and the kernel proceeds past it: the launch completes without fault or hang, and the guarded bulk copy's mbarrier phase then completes with the copied data correct ([`ublkcp.md`](../../sm90/instr/ublkcp.md) § Multicast / cluster → Cluster sync; probe [`test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py)).
- **No timing measured** — [`../MEASUREMENTS.md`](../MEASUREMENTS.md) lists this mnemonic with no measurement and the family note records no probe line, so the `6 cycles` above is the dump's resource model, not a measured number; the probe brackets the wait `[7:7:{}:5:1]` (no scoreboard claim, stall 5) and nothing was timed.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ucgabar_wait.md`](../../sm90/instr/ucgabar_wait.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ucgabar_wait.md`](../../sm100/instr/ucgabar_wait.md) | mentions `UCGABAR_WAIT` 2× |
| architecture note | [`sm103/instr/ucgabar_wait.md`](../../sm103/instr/ucgabar_wait.md) | mentions `UCGABAR_WAIT` 2× |
| architecture note | [`sm107/instr/ucgabar_wait.md`](../../sm107/instr/ucgabar_wait.md) | mentions `UCGABAR_WAIT` 2× |
| decoder | [`tools/decode_ucgabar.py`](../../../tools/decode_ucgabar.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_sm100_ublkcp_multicast.py`](../../../tests/asm_construct/probe_sm100_ublkcp_multicast.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ucgabar_wait_` | `0x1dc7` | `-` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UCGABARWAIT` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |

## Encoding

Bit map of the first layout (`ucgabar_wait_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ucgabar_wait_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ucgabar_wait_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `UCGABAR_WAIT` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ucgabar_wait.md`](../../sm90/instr/ucgabar_wait.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
