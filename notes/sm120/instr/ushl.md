# USHL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`USHL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1299`, `0x1499`, `0x1899`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform shift left** — `SHL`'s uniform twin: `USHL[.C|.W] URd, URa, URb|imm` shifts `URa`
left by the count held in `URb` or in an immediate.  `CWMode` (field [75]) selects clamp
(`C`, the default) or wrap (`W`) of the count; the guard is the uniform predicate `UPg` at
[14:12]/[15].  Three CLASSes in the sm120 dump: register count (`0x1299`, `URd, URa, URb`),
immediate count (`0x1899`, `URd, URa, imm32`), and a third whose A source is the immediate
`Sa` field with a register count (`0x1499`) — the uniform datapath has no constant-bank
operand class.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — nothing mnemonic-specific is measured: `USHL` has no
  functional test and no edge-case sweep in the repo, and its sm_90-side note is dump-derived
  only ([`sm90/instr/ushl.md`](../../sm90/instr/ushl.md)).
- **RTX 5090 (GB202)** — pipe level only: `USHL URd, UR8, UR9` is one of the 46 coupled forms
  in the exhaustive sweep, and every representative takes exactly 261 clocks for 256
  independent operations, i.e. one uniform instruction per clock per subcore
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput,
  [`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.C` (default) clamps shift amount at 32 (`→ 0`) and `.W` wraps modulo 32 ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ushl.md`](../../sm90/instr/ushl.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/ushl.md`](../../sm100/instr/ushl.md) | mentions `USHL` 2× |
| architecture note | [`sm103/instr/ushl.md`](../../sm103/instr/ushl.md) | mentions `USHL` 2× |
| architecture note | [`sm107/instr/ushl.md`](../../sm107/instr/ushl.md) | mentions `USHL` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ushl__URURUR_URURUR` *(ALT)* | `0x1299` | `/CWMode("C"):cw :URd :URa :URb` |
| `ushl__URuIUR_URIR` *(ALT)* | `0x1899` | `/CWMode("C"):cw :URd :URa *:Sb` |
| `ushl_imm_` *(ALT)* | `0x1499` | `/CWMode("C"):cw :URd *:Sa :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@USHF_Ib_URc`, ``SIDL_NAMES@USHF_URb_Ic`, ``SIDL_NAMES@USHF_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ushl__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:76] | `memdesc` | 1 | *0 |
| [75:75] | `sz` | 1 | `cw` |
| [74:73] | `space` | 2 | *3 |
| [80:80] | `ftz` | 1 | *0 |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ushl__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushl__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ushl__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ushl__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ushl__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushl__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ushl__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ushl_imm_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushl_imm_` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ushl_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `USHL` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ushl.md`](../../sm90/instr/ushl.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
