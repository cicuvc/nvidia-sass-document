# VOTEU — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`VOTEU` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x886`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform warp vote / ballot.**  `VOTEU[.ALL|.ANY|.EQ] URd, UPu, [!]Pp` performs the same
warp reduction as `VOTE` over the per-lane predicate `Pp`, but lands the results in uniform
storage: the 32-bit ballot mask (bit `L` = lane `L`'s effective `Pp`) in uniform register
`URd`, and the vote boolean in uniform predicate `UPu`.  `voteop`[73:72] picks the reduction
(ALL=0 AND, ANY=1 OR, EQ=2 all-active-equal; 3 is illegal, `ILLEGAL_INSTR_ENCODING_ERROR`),
`URd` defaults to URZ, the PTX `membermask` is dropped, and `Pp` may be negated.  ptxas
chooses it only when the ballot/vote result is warp-uniform: `__activemask()` lowers to
`VOTEU.ANY URd, UPT, PT` (source `Pp`=PT, so every active lane votes true).

Single CLASS `voteu_`, opcode `0x886` (`VOTE` 0x806 + bit7), `udp_pipe`,
`INST_TYPE_COUPLED_MATH` with scoreboards pinned to 7 (fixed latency).  `voteop`/`Pu`/`Pp`/
`Pp`-negate sit at the same bit positions as VOTE; only the destination field changes —
uniform register `URd`[21:16] (6-bit) instead of the 8-bit `Rd`, and uniform predicate `UPu`
instead of `Pu`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the ballot is a per-lane mask, *not* the VOTE-style
  0xFFFFFFFF/0 reduction mirror: `P0 = (tid<8)` gives 0x000000FF with ANY/ALL/EQ reductions
  UP0 = 1/0/0, `!P0` gives 0xFFFFFF00, and all-true/all-false/EQ-half cases were checked
  ([`sm90/instr/voteu.md`](../../sm90/instr/voteu.md) § Conclusion; probe
  [`test_voteu.py`](../../../tests/asm_construct/test_voteu.py)).
- **RTX 5090** — real code confirms the `__activemask()` lowering: `VOTEU.ANY UR4, UPT, PT`;
  round-trip encodings cover the ALL/EQ modes and the omitted-`URd` (URZ) text form
  (decoder [`decode_voteu.py`](../../../tools/decode_voteu.py)).
- **RTX 5090** — `UPu` really writes the uniform predicate register file: a preceding
  `VOTEU.ANY UP2, PT` makes `UP2UR` read bit 2 set (mask 4), so the two instructions compose
  ([`sm90/instr/up2ur.md`](../../sm90/instr/up2ur.md) § Semantics).
- **Not measured on the sm_120 part** — no latency or cadence probe exists for VOTEU; the
  1-cycle `UPu` producer row is the ISA latency-table claim, and the RTX 5090 fixed-`udp_pipe`
  throughput figure (0.975 inst/clock) must not be extended to VOTEU merely because it shares
  the pipe name ([`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/voteu.md`](../../sm90/instr/voteu.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm90+sm120-silicon`, Tier confidence `high`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/voteu.md`](../../sm100/instr/voteu.md) | mentions `VOTEU` 2× |
| architecture note | [`sm103/instr/voteu.md`](../../sm103/instr/voteu.md) | mentions `VOTEU` 2× |
| architecture note | [`sm107/instr/voteu.md`](../../sm107/instr/voteu.md) | mentions `VOTEU` 2× |
| decoder | [`tools/decode_voteu.py`](../../../tools/decode_voteu.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_voteu.py`](../../../tests/asm_construct/test_voteu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tcgen05_alloc_multiwarp_v1_sm100.py`](../../../tests/asm_construct/test_tcgen05_alloc_multiwarp_v1_sm100.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_up2ur.py`](../../../tests/asm_construct/test_up2ur.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `voteu_` | `0x886` | `[/voteop] :URd :UPu [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`voteu_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:72] | `memType` | 2 | `voteop` |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | `UPu` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `voteu_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid voteop field value |
| `voteu_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `voteu_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm90+sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
