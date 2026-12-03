# FSETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FSETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x20b`, `0x80b`, `0x1c0b`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 compare written to two predicates:** `Pu = (Ra FCMP Rb) BOP Pp` and
`Pv = (¬(Ra FCMP Rb)) BOP Pp` — the Bop is applied to the comparison and to its negation, so
the pair is complementary only for AND.  `FCMP` is the 16-value enum in `fcomp` [79:76],
`BOP` is `bop` [75:74] with input predicate `[!]Pp`; `Pu` sits at [83:81] and `Pv` at [86:84].
Sources accept `-`/`||` and `ftz` [80].  There is no register destination
(`IDEST_SIZE = 0`), so [23:16] is unused.

The dumped sm120 form has 6 CLASS: `fsetp__RRR_RRR` 0x20b, `fsetp__RIR_RIR` 0x80b,
`fsetp__RUR_RUR` 0x1c0b plus three `fsetp_simple_*` alternates over the same opcodes, which
drop the Bop and the `Pp` input.  Unlike FSET there is no `.BF` prefix.  The sm_90 const-bank
classes (`RCR`, `RCxR`) are absent from the sm_120 dump (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 16 FCMP types across operand pairs OK: the six ordered
  ops (LT..GE) are FALSE when either operand is NaN, the six `*U` ops TRUE on NaN, `NUM` =
  ordered, `NAN` = unordered, `F`/`T` constant; `.FTZ` flushes denormal inputs
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Verified (SM120 bit-level
  verification, 2026-08)).
- **RTX 5090** — correction: `Pv = (¬cmp) BOP Pp`, not `¬Pu`.  The two outputs apply the Bop
  to the comparison and its negation, so `FSETP.LT.OR P0, P1, 1, 2, PT` gives P0=1, P1=1;
  `tests/asm_construct/test_fmnmx_fset.py` covers AND/OR/XOR with both input-predicate values
  plus a real `P2` source.
- **RTX 5090 (pipe level)** — FSETP is one of the five-credit ALU-Lite forms rather than the
  ~3-credit register `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths), and it has
  no GPR result to forward.
- **RTX 5090** — predicate forwarding: 3 fine / 4 safe to a selector operand or `P2R`, 7 fine
  / 12 coarse to an instruction guard or CBU branch.  Only the primary `Pu` destination was
  measured; the complementary `Pv` output is expected to share the same production event but
  still needs a separate alias/output-port check
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **Not measured**: the `_simple` alternates, and an explicit `Pv` alias/output-port check
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — `_simple` single-predicate form (`FSETP.LT P1, R8, R9`) verified ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a0b`, `0xa0b`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `FSETP` 5× |
| architecture note | [`sm100/instr/fsetp.md`](../../sm100/instr/fsetp.md) | mentions `FSETP` 2× |
| architecture note | [`sm103/instr/fsetp.md`](../../sm103/instr/fsetp.md) | mentions `FSETP` 2× |
| decoder | [`tools/decode_fsetp.py`](../../../tools/decode_fsetp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/fsetp_test.cu`](../../../tests/fsetp_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fsetp__RIR_RIR` | `0x80b` | `[/fcomp] /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra :Sb [!]:Pp` |
| `fsetp__RRR_RRR` | `0x20b` | `[/fcomp] /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra [-] [||] :Rb [!]:Pp` |
| `fsetp__RUR_RUR` | `0x1c0b` | `[/fcomp] /FTZ("noftz"):ftz [/bop] :Pu :Pv [-] [||] :Ra [-] [||] :URb [!]:Pp` |
| `fsetp_simple__RIR_RIR` *(ALT)* | `0x80b` | `[/fcomp] /FTZ("noftz"):ftz :Pu [-] [||] :Ra :Sb` |
| `fsetp_simple__RRR_RRR` *(ALT)* | `0x20b` | `[/fcomp] /FTZ("noftz"):ftz :Pu [-] [||] :Ra [-] [||] :Rb` |
| `fsetp_simple__RUR_RUR` *(ALT)* | `0x1c0b` | `[/fcomp] /FTZ("noftz"):ftz :Pu [-] [||] :Ra [-] [||] :URb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FSETP_Imm`, ``SIDL_NAMES@FSETP_Rb`, ``SIDL_NAMES@FSETP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fsetp__RIR_RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:76] | `cmp` | 4 | `fcomp` |
| [80:80] | `ftz` | 1 | `ftz` |
| [75:74] | `iswzA` | 2 | `bop` |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fsetp__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fsetp__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsetp__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsetp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fsetp__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fsetp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fsetp__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsetp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `fsetp__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fsetp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsetp__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsetp_simple__RIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp_simple__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsetp_simple__RIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsetp_simple__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp_simple__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `fsetp_simple__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `fsetp_simple__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fsetp_simple__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fsetp_simple__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `fsetp_simple__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fsetp_simple__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
