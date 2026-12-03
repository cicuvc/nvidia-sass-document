# SHL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`SHL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x219`, `0x419`, `0x819`, `0x1c19`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Plain left shift:** `SHL` is an `*(ALT)*` class of the same opcode family as `SHF`, differing only in the
bits that `SHF` uses as modifiers ([`sm90/instr/shl.md`](../../sm90/instr/shl.md) § Variants).

- The dump fixes direction bit [76] to 0 (`.L`), `fmt` bits [74:73] to 3 (the `SHF.*.U32` value), half-select
  bit [80] to 0 (`LO`) and the funnel-high register field [71:64] to `*255` (RZ).  So `SHL Rd, Ra, Rb` is the
  `SHF.L.U32 Rd, Ra, Rb, RZ` decode: `Rd = low32(Ra << amount)` with no second funnel half.
- `cw` bit [75] (`.C` default / `.W`) is the only modifier left: `.C` **clamps** shift amounts `>= 32` to `32`
  (producing `0`), while `.W` **wraps** shift amounts modulo 32 (`amount & 31`).  There is no 64-bit and no
  arithmetic form.

The sm_120 dump has 4 CLASS: `shl__RRR_RRR` (`0x219`), `shl__RUR_RUR` (`0x1c19`, amount in a UR),
`shl__RuIR_RIR` (`0x819`, amount as an immediate) and `shl_imm_` (`0x419`).  The last one mirrors `SHF`'s
`0x419` shape rather than its own: the **value** is the 32-bit immediate and the amount comes from a
register, so it renders as `SHL Rd, imm, Rb`.  The sm_90 constant-bank classes `RCR` (`0xa19`) and `RCxR`
(`0x1a19`) are **absent** from sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — functional verification across shift amounts `0, 1, 4, 31, 32, 33, 40, 64`
  confirms `.C` (default) clamps at 32 (`amt >= 32 → 0x00000000`) and `.W` wraps modulo 32
  (`32 → amt 0`, `33 → amt 1`, `40 → amt 8`, `64 → amt 0`)
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — `SHL` is one of the exhaustively measured ALU-Heavy mnemonics: gap 2 into an
  ALU-Heavy consumer, 3 fine / 4 safe into an ALU-Lite consumer, and gap 2 into an FMA-Lite consumer (the one
  row `SHL` shares with `IADD3`/`LOP3`/`PRMT`/`SGXT`)
  ([`../aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — the leaf runs about 0.5 inst/clock with an admission window of about 12 outstanding
  operations per subcore; the shift/logic/shift-add members of ALU Heavy expose one approximately two-clock
  admission domain ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family
  admission, § Simple INT; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).

## sm_90 ↔ sm_120

Present in both dumps: **6** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a19`, `0xa19`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/shl.md`](../../sm90/instr/shl.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `SHL` 3× |
| architecture note | [`sm100/instr/shl.md`](../../sm100/instr/shl.md) | mentions `SHL` 2× |
| architecture note | [`sm103/instr/shl.md`](../../sm103/instr/shl.md) | mentions `SHL` 2× |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_b200_raw_recheck.py`](../../../tests/asm_construct/probe_b200_raw_recheck.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `shl__RRR_RRR` *(ALT)* | `0x219` | `/CWMode("C"):cw :Rd :Ra :Rb` |
| `shl__RUR_RUR` *(ALT)* | `0x1c19` | `/CWMode("C"):cw :Rd :Ra :URb` |
| `shl__RuIR_RIR` *(ALT)* | `0x819` | `/CWMode("C"):cw :Rd :Ra *:Sb` |
| `shl_imm_` *(ALT)* | `0x419` | `/CWMode("C"):cw :Rd *:Sa :Rb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@SHF_Imm_Rc`, ``SIDL_NAMES@SHF_Rb_Imm`, ``SIDL_NAMES@SHF_Rb_Rc`, ``SIDL_NAMES@SHF_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`shl__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:76] | `memdesc` | 1 | *0 |
| [75:75] | `sz` | 1 | `cw` |
| [74:73] | `space` | 2 | *3 |
| [80:80] | `ftz` | 1 | *0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | *255 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `shl__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shl__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shl__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shl__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `shl__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shl__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shl__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shl__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `shl__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `shl__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shl__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shl__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `shl__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `shl__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `shl_imm_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `shl_imm_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `shl_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `shl_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `SHL` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/shl.md`](../../sm90/instr/shl.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
