# UCGABARGET — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UCGABARGET` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x15c7`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

`@UPg UCGABARGET URd` reads the thread-block-cluster (CGA) barrier's current token/phase out
of the on-chip `CGABARRIER` resource into a **uniform register** `URd`.  One uniform
destination, no GPR operand, no immediate and no target; the guard is the **uniform
predicate** `UPg` ([14:12], with the `@!UP` invert at [15]).  It is a `CGABAR_READERS` member
and does **not** block — it samples the state, so a reader following `UCGABARARV`/`UCGABARSET`
is modelled with a **6-cycle** true dependency
([`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md) § Latency).  The sm_120 dump gives
`INST_TYPE_COUPLED_MATH`, `MIN_WAIT_NEEDED=0`, a 32-bit `IDEST_SIZE`, and a third
legal-encoding condition the other family members do not have — `OOR_REG_ERROR` "Uniform
register URd is out of range" — beside `Can only be used with CS` and the shared
batch_t/usched_info condition.

Opcode **0x15c7**, `udp_pipe`.  `UCGABARGET` is **the same opcode and the same operation
under a second spelling** — the sm_120 dump carries this one as the ALT CLASS `ucgabarget_`;
the sibling sm_120 note is [`ucgabar_get.md`](ucgabar_get.md) and the sm_90 family note is
[`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md).  Neither spelling is produced by the
sampled toolchain (cooperative-groups arrive/wait lower to `UCGABAR_ARV`/`_WAIT`) and
nvdisasm does not render the opcode — hand-patching gives raw bytes only — so the
uniform-destination placement is dump-derived rather than observed in disassembly.

## Measured behaviour

- **No silicon measurement.** This opcode appears in no probe or test in the repo, and the
  family note records no host or probe line for it; its only evidence is the single
  field-level decoder vector (`UCGABAR_GET UR5`) in
  [`ucgabar_get.md`](../../sm90/instr/ucgabar_get.md) § Verified encodings.  The family's one
  hardware run is the ARV + WAIT pair in the 2-CTA cluster probe
  (`tests/asm_construct/test_ublkcp_multicast.py`), which does not execute GET.
- **No latency or throughput measurement**, and the `udp_pipe` numbers in
  [`udp_urf_topology.md`](../udp_urf_topology.md) do not transfer: that note measures coupled
  uniform scalar math and states the results must not be applied to
  "TMA commands and cluster/barrier control operations" merely because their static pipe name
  is also `udp_pipe`.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ucgabarget.md`](../../sm90/instr/ucgabarget.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ucgabarget.md`](../../sm100/instr/ucgabarget.md) | mentions `UCGABARGET` 3× |
| architecture note | [`sm103/instr/ucgabarget.md`](../../sm103/instr/ucgabarget.md) | mentions `UCGABARGET` 3× |
| architecture note | [`sm107/instr/ucgabarget.md`](../../sm107/instr/ucgabarget.md) | mentions `UCGABARGET` 3× |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ucgabarget_` *(ALT)* | `0x15c7` | `:URd` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UCGABARGET` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |

## Encoding

Bit map of the first layout (`ucgabarget_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `URd` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ucgabarget_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `ucgabarget_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ucgabarget_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `UCGABARGET` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ucgabarget.md`](../../sm90/instr/ucgabarget.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
