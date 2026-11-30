# P2R — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`P2R` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x203`, `0x803`, `0x1c03`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Predicate file → GPR byte.**  `P2R.Bsel Rd, PR, Ra, mask` yields `Rd = Ra` with byte[`Bsel`] replaced by
`(predicate_file & mask) | (Ra_byte & ~mask)`: `mask` bit *i* (`0..6`) selects `P`*i*, bit 7 of
`PR` always reads as **0** (there are no condition codes beyond `P0`–`P6`, and `PT` is not
exposed at bit 7; setting `mask` bit 7 clears bit 7 of the destination byte to 0, while leaving
`mask` bit 7 clear preserves `Ra`'s bit 7).  Mask bits above bit 7 (`mask > 0xff`) are ignored —
only the single byte selected by `Bsel` is modified.  `PR` is a single-valued token standing for
the whole predicate register file (it has no encoding bits).  `Bsel` (`B3B0`) sits at [77:76] and
picks which of the four GPR bytes is written — `B0` is the default and is hidden in the text.
`IDEST_SIZE` is 32, `Ra`/`Rb` must not be `R254`, and the dump pins `dst_wr_sb` to 7 (no write
scoreboard of its own; `INST_TYPE_COUPLED_MATH`).

The sm_120 dump carries 4 CLASS: `RRR` `0x203`, `RuIR` `0x803`, `RUR` `0x1c03`, plus the `p2r_simple_` ALT that pins
the merge base and mask and therefore packs straight into `B0`.  The sm_90 const-bank shapes (`RCR` `0xa03`, `RCxR`
`0x1a03`) are absent, so the mask is a register, an immediate or a uniform register
([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Variant overview, § Fields (128-bit)).  This is the predicate
save/restore primitive: spill the PR file into a byte of a scratch GPR before clobbering predicates, and merge it
back with `R2P`.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `P2R R3, PR, R0, 0x7f` packs P0–P6 (mask `0x7f`) into byte 0 of `R3` and leaves the
  other bytes from `R0` ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Semantics (verified)); the `.B1`/`.B2`/`.B3`
  suffixes really move that byte, landing it in successive positions of the stored dword
  ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Behavior of non-default Bsel).
- **RTX 5090 (GB202, sm_120)** — bit 7 of `PR` always reads as `0` and mask bits above `0xff`
  are ignored: with `P0..P6 = 0` and `R8 = 0x112233ff`, `mask = 0x7f` yields `0x11223380`
  (preserving `R8[7]`) while `mask = 0xff` and `0xffffffff` both yield `0x11223300`; with
  `P0..P6 = 1`, `mask = 0xff` and `0xffffffff` both yield `0x1122337f`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — GPR write→read visibility (poison-register method): an isolated `P2R; STG.E` pair is fresh at min
  stall **1**, but inside a store burst it needs **3** (different destination register) to **4** (same register
  reused); the stale read is the *register write* edge, not a stale predicate read — `ISETP.F; ISETP.T; P2R` is
  fresh at stall=1, and long `.reuse`/`.URb` chains are hand-scheduled at stall 8
  ([`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) § Scheduling: P2R → STG.E register-write visibility (SM120 empirical)).
- **RTX 5090** — as an ALU-Heavy producer its GPR result reaches an ALU-Heavy `IADD3` at **gap 2**, an ALU-Lite
  consumer at 3 fine / **4 safe coarse** and an FMA-Lite consumer at 3 fine / **4 safe coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § GPR result matrix).
- **RTX 5090** — on the read side an arithmetic ALU-Heavy predicate (`IADD3.Pu`/`PSETP`/`PLOP3`/`HSETP2`) loops back
  into the `P2R` read at **gap 2** while an `R2P` file update needs 3 fine / **4 coarse**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix); an `FSETP`/`ISETP`/`IADD`-`Pu`
  producer reaches a `P2R` read at 3 fine / **4 coarse** ([`alulite_latency.md`](../alulite_latency.md) § Predicate
  results).
- Round-trip decoder: [`../../../tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) (real RIR vectors plus
  RRR/byte-select round-trips).

## sm_90 ↔ sm_120

Present in both dumps: **6** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a03`, `0xa03`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/p2r.md`](../../sm90/instr/p2r.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Scheduling: P2R → STG.E register-write visibility (SM120 empirical), § Verified encodings (sm_90, CUDA 13.1), § Behavior of non-default Bsel — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `P2R` 9× |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `P2R` 7× |
| architecture note | [`sm90/arch/usched_latency.md`](../../sm90/arch/usched_latency.md) | mentions `P2R` 7× |
| decoder | [`tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) | bit-exact decode against real encodings |
| test / probe | [`tests/p2r_test.cu`](../../../tests/p2r_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_pred_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_pred_issue_to_use.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `p2r__RRR_RRR` | `0x203` | `/B3B0("B0"):insert :Rd PR:Pr :Ra :Rb` |
| `p2r__RUR_RUR` | `0x1c03` | `/B3B0("B0"):insert :Rd PR:Pr :Ra :URb` |
| `p2r__RuIR_RIR` | `0x803` | `/B3B0("B0"):insert :Rd PR:Pr :Ra *:Sb` |
| `p2r_simple_` *(ALT)* | `0x803` | `/B3B0("B0"):insert :Rd PR:Pr` |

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
| `SIDL_NAME` | ``SIDL_NAMES@P2R_Imm`, ``SIDL_NAMES@P2R_Rb`, ``SIDL_NAMES@P2R_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`p2r__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `insert` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `p2r__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `p2r__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `p2r__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `p2r__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `p2r__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `p2r__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `p2r__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `p2r__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `p2r__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `p2r__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `p2r__RuIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `p2r__RuIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `p2r__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `p2r__RuIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `p2r_simple_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `p2r_simple_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
