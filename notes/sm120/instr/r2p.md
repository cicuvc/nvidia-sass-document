# R2P — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`R2P` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x204`, `0x804`, `0x1c04`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**GPR byte → predicate file.**  `R2P.Bsel PR, Ra, mask` writes the predicate register file from byte[`Bsel`] of `Ra`,
only for the predicates selected by `mask` (`mask` bit *i* → `P`*i* for `i = 0..6`); `PR` is a single-valued token for
the whole file and carries no encoding bits.  `Bsel` (`B3B0`) sits at [77:76] — `B0` is the default and is hidden in
the text — and selects byte `0..3` of `Ra` (`B0`=[7:0], `B1`=[15:8], `B2`=[23:16], `B3`=[31:24]).  The dump pins
`dst_wr_sb` to 7.  Unlike `P2R` there is no GPR destination at all (`IDEST_SIZE` 0): the instruction writes only the
predicate file, so the source note treats it as a file/merge update rather than an arithmetic predicate result.

The sm_120 dump carries 3 CLASS: `RRR` `0x204`, `RIR` `0x804` and `RUR` `0x1c04`.  The sm_90 const-bank `RCR`
`0xa04` / `RCxR` `0x1a04` shapes are absent, so the mask is a register, an immediate or a uniform register
([`sm90/instr/r2p.md`](../../sm90/instr/r2p.md) § Variant overview, § Fields (128-bit)).  Typical use is the mirror
of `P2R`: turn an integer bitmask back into predicates for branching, and restore a spilled PR file.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `R2P PR, R2, 0xa` sets P1 and P3 (mask `0xa`) from byte 0 of `R2` and leaves the
  other predicates unchanged ([`sm90/instr/r2p.md`](../../sm90/instr/r2p.md) § Semantics (verified)).
- **RTX 5090 (GB202, sm_120)** — all four `.Bsel` byte selectors (`B0`–`B3`) are silicon-verified
  with `R8 = 0x55aa3311` and `mask = 0x7f`: `R2P.B0 → 0x11`, `R2P.B1 → 0x33`, `R2P.B2 → 0x2a`
  (`0xaa & 0x7f`), `R2P.B3 → 0x55`
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — its predicate-file update is *slower* than an arithmetic predicate result: an ALU-Lite selector or
  a `P2R` read sees it at 3 fine / **4 safe coarse**, and an instruction guard or a CBU branch only at 7 fine /
  **12 coarse**, whereas `IADD3.Pu`/`PSETP`/`PLOP3`/`HSETP2` reach the `P2R` path at **2**
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — the consolidated table states the same split: `R2P` whole-file merge 3 fine / **4 safe** to
  selector and `P2R`, 7 fine / **12 safe** to guard/CBU
  ([`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) § 8.2 ALU-Heavy
  predicate producer).
- **RTX 5090** — as a GPR-consuming ALU-Heavy op it belongs to the measured catalog's ALU-Heavy `int_pipe` group
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog); its own result is a
  predicate only, so no GPR bypass row exists for it.
- Round-trip decoder: [`../../../tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) (real RIR vectors plus
  byte-select round-trips).

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`.

sm_90-only encodings: `0x1a04`, `0xa04`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/r2p.md`](../../sm90/instr/r2p.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified), § Verified encodings (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`aluheavy_latency.md`](../aluheavy_latency.md) | mentions `R2P` 4× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `R2P` 3× |
| architecture note | [`sm100/instr/r2p.md`](../../sm100/instr/r2p.md) | mentions `R2P` 2× |
| decoder | [`tools/decode_p2r_r2p.py`](../../../tools/decode_p2r_r2p.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fmaheavy_wide_latency.py`](../../../tests/asm_construct/probe_fmaheavy_wide_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_alu_throughput.py`](../../../tests/asm_construct/probe_scalar_alu_throughput.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `r2p__RIR` | `0x804` | `PR:PR :Ra /B3B0("B0"):a_bsel *:Sb` |
| `r2p__RRR` | `0x204` | `PR:PR :Ra /B3B0("B0"):a_bsel :Rb` |
| `r2p__RUR` | `0x1c04` | `PR:PR :Ra /B3B0("B0"):a_bsel :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@R2P_Imm`, ``SIDL_NAMES@R2P_Rb`, ``SIDL_NAMES@R2P_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`r2p__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [31:24] | `Ra` | 8 | `Ra` |
| [77:76] | `op` | 2 | `a_bsel` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `r2p__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2p__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2p__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `r2p__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2p__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `r2p__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `r2p__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `r2p__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `r2p__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `r2p__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `r2p__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
