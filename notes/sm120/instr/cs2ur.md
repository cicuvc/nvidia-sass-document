# CS2UR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`CS2UR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x8cb`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Special counter → uniform register:** `CS2UR URd, SRa` reads the special register selected by
the 8-bit index `SRa[79:72]` into uniform register `URd`; it is the uniform-datapath counterpart of
`CS2R` (same special-register operand), and `clock()`/`clock64()` emit `CS2R` for the
`SR_CLOCKLO`/`SR_CLOCKHI` counters ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).

1 CLASS in the sm120 dump (`cs2ur_`), type `INST_TYPE_COUPLED_MATH` on `udp_pipe` with
`MIN_WAIT_NEEDED` 0 and no `VIRTUAL_QUEUE` property.  The operand grammar carries an optional
`sz` size modifier (spelled `/QInteger("64")` in the dump) whose bit [80] widens both ends:
`IDEST_SIZE` is `32 + ((sz==64))*32` and `ISRC_A_SIZE` follows the same expression, so the
64-bit form moves a uniform-register pair and the dump raises `MISALIGNED_REG_ERROR` for it.
`src_rel_sb` and `dst_wr_sb` are both pinned `*7`, so the result has **no write scoreboard** and a
consumer must pad statically.  The mnemonic is Blackwell-only — absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions referenced from these notes).

## Measured behaviour

- **No `CS2UR`-specific measurement exists on any host** — no probe times, decodes from silicon or
  executes it.  The closest measured statement is scope: the RTX 5090 UDP topology note names
  `S2UR`/`CS2UR` among the cross-domain or decoupled producers and says its
  one-operation-per-clock results describe only the coupled scalar class and must not be applied
  to them ([`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes,
  § Fixed scalar UDP throughput) — while the sm120 dump labels `CS2UR`
  `INST_TYPE_COUPLED_MATH`.  No measurement resolves that labelling difference.
- **RTX 5090** — the counter reads a compiler emits for `clock()`/`clock64()` come from `CS2R`,
  the GPR form, not from `CS2UR`; `SR_CLOCKLO` was measured nonzero through the sibling `S2UR`
  read, the nearest verified special-register behaviour
  ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).
- **RTX 5090** — the `.64` alignment condition, the 32-vs-64-bit `IDEST_SIZE` and the missing
  write scoreboard are dump claims; only the `S2UR`/`CS2R` reads above are silicon-verified, so
  `CS2UR`'s dependent latency is unmeasured.

## sm_90 ↔ sm_120

`CS2UR` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm107/instr/cs2ur.md`](../../sm107/instr/cs2ur.md) | mentions `CS2UR` 3× |
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `CS2UR` 2× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `CS2UR` 1× |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `cs2ur_` | `0x8cb` | `/QInteger("64"):sz :URd SpecialRegister:SRa` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32 + ((sz==`QInteger@"64"))*32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32 + ((sz==`QInteger@"64"))*32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@CS2UR` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`cs2ur_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `sz` |
| [23:16] | `Rd` | 8 | `URd` |
| [79:72] | `imm8` | 8 | `SRa` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `cs2ur_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `cs2ur_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `cs2ur_` | `OOR_REG_ERROR` | Register is out of range |
| `cs2ur_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `cs2ur_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `CS2UR`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
