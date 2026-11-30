# UFLO — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFLO` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x12bd`, `0x18bd`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform find-leading-bit boundary:** `URd = boundary(URb)`, scanning from bit 31 down for the
first bit that **differs from bit 31** — not a plain leading-one count.  `bit31 = 0` gives the
highest set bit; `bit31 = 1` gives the highest *cleared* bit below the leading run of ones; an
all-equal input (`0` or `0xFFFFFFFF`) gives `0xFFFFFFFF` (no boundary).  Modifiers: `[~]` on the
source inverts it first, and `.SH` reports `31 - boundary`, i.e. the length of the leading run.
The result also lands in the uniform predicate pair `UPu`.  Two CLASSes: register (`0x12bd`,
`URb`) and 32-bit immediate (`0x18bd`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the boundary reading is what the hardware implements, verified
  against every single-bit input, leading one/zero runs and the two sentinels: `0xC0000000 → 29`,
  `0xFFFF0000 → 15`, `0x80000000 → 30`, all-equal → `0xFFFFFFFF`; `.SH` gives `0xFFFF0000 → 16`
  (= the leading run length), `[~]` inverts the input before the scan, and both the register and
  the immediate opcode behave the same
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Semantics, verified with
  `../../../tests/asm_construct/test_uflo.py`).
- **RTX 5090** — the same run verified the uniform predicate pair output (`UPu`) for the
  boundary value; no ptxas or libcublas emission of `UFLO` was found in the sm_90 captures, so
  the instruction is only reachable through hand-built SASS
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Semantics).
- **Static latency table (not measured)** — `UFLO` belongs to the `UDP_subset` group: output
  1–7 cycles, true dependency 4–12 cycles
  ([`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) § Latency).  The uniform datapath itself
  measures one fixed scalar UDP instruction per clock per subcore with no UDP forwarding
  ([`../udp_urf_topology.md`](../udp_urf_topology.md)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uflo.md`](../../sm90/instr/uflo.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/uflo.md`](../../sm100/instr/uflo.md) | mentions `UFLO` 2× |
| architecture note | [`sm103/instr/uflo.md`](../../sm103/instr/uflo.md) | mentions `UFLO` 2× |
| architecture note | [`sm107/instr/uflo.md`](../../sm107/instr/uflo.md) | mentions `UFLO` 2× |
| decoder | [`tools/decode_usgxt_uflo.py`](../../../tools/decode_usgxt_uflo.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_uflo.py`](../../../tests/asm_construct/test_uflo.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uflo__URURUR_URURUR` | `0x12bd` | `/FMT("S32"):fmt /SH("nosh"):sh :URd :UPu [~] :URb` |
| `uflo__URuIUR_URuIR` | `0x18bd` | `/FMT("S32"):fmt /SH("nosh"):sh :URd :UPu *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UFLO_Ib`, ``SIDL_NAMES@UFLO_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uflo__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | `sh` |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | `UPu` |
| [39:32] | `Rb` | 8 | `URb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@invert |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uflo__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uflo__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uflo__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uflo__URuIUR_URuIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uflo__URuIUR_URuIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
