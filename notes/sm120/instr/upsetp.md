# UPSETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`UPSETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x89c`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform predicate-set-predicate: predicate logic of uniform predicates alone.**  `upsetp_`
combines three uniform predicates `UPp`, `UPq`, `UPr` — each with `!` inversion — through two
boolean ops (`bop0`, `bop1`, each AND/OR/XOR) and writes `UPu` [83:81] and `UPv` [86:84];
`upsetp_simple_` drops the second op and the `UPv` output.  Neither a register source nor a
register destination exists — the class declares no `ISRC_*_SIZE`/`IDEST_SIZE` — so its only
data field is the 16-bit `lop` at [76:72]+[66:64]+[23:16], filled from
`TABLES_op_4(bop0,bop1,UPp@not,UPq@not,UPr@not)`.  The dump does not spell out how the two ops
nest and no measured note settles it, so read the emitted `lop` rather than assuming a
left-to-right form; this is the same caution the GPR twin [`PSETP`](psetp.md) carries.
Predicate fields: `Pp` [89:87], `Pq` [79:77], `UPr` [70:68], `cop` [86:84], `Pu` [83:81].

Two CLASS over one opcode, `udp_pipe`, `INST_TYPE_COUPLED_MATH`, and `SIDL_NAME` is
`SIDL_NAMES@UPLOP3_0` — the encoder treats it as the 0-register form of the uniform
predicate-logic hardware.  The sm_90 dump carries the same two CLASS with the same operand
shapes and opcode ([`sm90/instr/upsetp.md`](../../sm90/instr/upsetp.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing `UPSETP`-specific is measured: no test drives its
  `bop0`/`bop1` combinations or reads a resulting predicate; the silicon evidence is pipe-level
  only.
- **RTX 5090 (GB202, sm_120)** — the pipe-level fact that does apply: `UPSETP` is one of the 46
  coupled-UDP forms for which 256 independent operations take exactly 261 clocks, `T(N) = N + 5`
  after a five-clock timing boundary — one operation per clock, and it sits in the sweep's
  "uniform predicate" row with `UISETP`, `UFSETP`, two-output `UPLOP3` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UPSETP.AND UP0, UP2, UP3`, with non-overlapping fixed
  input/output uniform predicates so the timed body has no predicate RAW chain
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)); no result
  is read back.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/upsetp.md`](../../sm90/instr/upsetp.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/upsetp.md`](../../sm100/instr/upsetp.md) | mentions `UPSETP` 2× |
| architecture note | [`sm103/instr/upsetp.md`](../../sm103/instr/upsetp.md) | mentions `UPSETP` 2× |
| architecture note | [`sm107/instr/upsetp.md`](../../sm107/instr/upsetp.md) | mentions `UPSETP` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `upsetp_` *(ALT)* | `0x89c` | `[/bop0] [/bop1] :UPu :UPv [!]:UPp [!]:UPq [!]:UPr` |
| `upsetp_simple_` *(ALT)* | `0x89c` | `[/bop0] :UPu [!]:UPp [!]:UPq` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UPLOP3_0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`upsetp_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [89:87] | `Pp` | 3 | `UPp` |
| [79:77] | `Pq` | 3 | `UPq` |
| [70:68] | `Pr` | 3 | `UPr` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |
| [76:72]+[66:64]+[23:16] | `lop` | 16 | TABLES_op_4(bop0,bop1,UPp@not,UPq@not,UPr@not) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `upsetp_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `upsetp_simple_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `upsetp_simple_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of bop0, UPp@not, UPq@not |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `UPSETP` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/upsetp.md`](../../sm90/instr/upsetp.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
