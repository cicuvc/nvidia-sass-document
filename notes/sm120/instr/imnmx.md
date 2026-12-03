# IMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x217`, `0x817`, `0x1c17`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer min/max with a select predicate.**  `comp = (Ra <= Rb)` in the `fmt` domain — `S32`
is the plain default, `U32`/`U64`/`S64` select via the format modifier at [73] — then
`comp |= Pq`, so `Pq=1` forces the compare true and turns the instruction into a select.  The
sense is `Pp`: min for `PT`, max for `!PT`.  Then
`Rd = comp ? Ra : Rb` (min) or `Rd = comp ? Rb : Ra` (max), `Pu = "Ra is the result source"`
(min: `comp`, max: `!comp`) and `Pv = (Ra != Rb) OR Pq`
([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 extended form).
`RIR` puts its immediate in `Rb`'s slot; `U64`/`S64` compare 64-bit register pairs.

This is the Blackwell-extended surface: the sm_120 dump has 12 CLASS — immediate, register and
uniform, each in a 6-operand (`Pu`,`Pv`,…,`Pq`), a 5-operand `_nopred` and a 64-bit form —
against the sm_90 dump's 5 plain 4-operand CLASS; ptxas emits `IMNMX` on neither part, it
prefers `VIMNMX` ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § IMNMX vs VIMNMX
comparison, § Variant overview — 5 variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the whole extended surface executes as specified: a 66-case
  battery (`S32`/`U32`/`U64`/`S64` × min/max × `Pq` 0/1, the `!P4` inversion, the `RIR`
  immediate and the `nopred` form) passes, with `Pu`/`Pv` read back through `P2R`
  ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 (Blackwell+) extended
  form, [`../../../tests/asm_construct/test_imnmx.py`](../../../tests/asm_construct/test_imnmx.py)).
- **RTX 5090** — hand-assembler gotcha from that run: the 64-bit source pairs must not use
  `R6`/`R7`, which hold the store address — register reuse there clobbered the address and
  faulted `700`/`717` until the pairs moved to `R10`–`R13`
  ([`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 extended form).
- **RTX 5090** — dynamic leaf is **ALU Lite**, like `VIMNMX`: 128 instances increment
  `smsp__inst_executed_pipe_fmaheavy_subpipe_alulite`
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog).
- **RTX 5090** — GPR result reaches an ALU-Lite `MOV`, an ALU-Heavy `IADD3` and an FMA-Lite
  `FADD` consumer all at **gap 2** ([`alulite_latency.md`](../alulite_latency.md) § GPR
  results).
- **RTX 5090** — admission: `IMNMX` is in the 5-credit ALU-Lite class with `IADD32I`, `ISETP`
  and `VIMNMX`, not the ≈3-credit `IADD`/`MOV`/`SEL` class
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured on the sm_120 part**: the timing of its `Pu`/`Pv` outputs (the predicate
  matrices cover `FSETP`/`ISETP`/`IADD`-`Pu`/`IADD3.Pu`, not `IMNMX`), and no sustained
  issue-to-use or self-conflict stream of its own.

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`.

sm_90-only encodings: `0x1a17`, `0xa17`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_75), § Verified: SM120 (Blackwell+) extended form — silicon-verified — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`alulite_latency.md`](../alulite_latency.md) | mentions `IMNMX` 3× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `IMNMX` 3× |
| architecture note | [`sm100/instr/imnmx.md`](../../sm100/instr/imnmx.md) | mentions `IMNMX` 2× |
| decoder | [`tools/decode_imnmx.py`](../../../tools/decode_imnmx.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_imnmx.py`](../../../tests/asm_construct/test_imnmx.py) | exercises the instruction (presence only) |
| test / probe | [`tests/imnmx_test.cu`](../../../tests/imnmx_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `imnmx_64__RIR_RsIR` | `0x817` | `[/fmt] :Pu :Pv :Rd :Ra *:Sb [!]:Pp [!]:Pq` |
| `imnmx_64__RRR_RRR` | `0x217` | `[/fmt] :Pu :Pv :Rd :Ra :Rb [!]:Pp [!]:Pq` |
| `imnmx_64__RUR_RUR` | `0x1c17` | `[/fmt] :Pu :Pv :Rd :Ra :URb [!]:Pp [!]:Pq` |
| `imnmx_64_nopred__RIR_RsIR` *(ALT)* | `0x817` | `[/fmt] :Pu :Pv :Rd :Ra *:Sb [!]:Pp` |
| `imnmx_64_nopred__RRR_RRR` *(ALT)* | `0x217` | `[/fmt] :Pu :Pv :Rd :Ra :Rb [!]:Pp` |
| `imnmx_64_nopred__RUR_RUR` *(ALT)* | `0x1c17` | `[/fmt] :Pu :Pv :Rd :Ra :URb [!]:Pp` |
| `imnmx__RIR_RsIR` | `0x817` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra *:Sb [!]:Pp [!]:Pq` |
| `imnmx__RRR_RRR` | `0x217` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra :Rb [!]:Pp [!]:Pq` |
| `imnmx__RUR_RUR` | `0x1c17` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra :URb [!]:Pp [!]:Pq` |
| `imnmx_nopred__RIR_RsIR` *(ALT)* | `0x817` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra *:Sb [!]:Pp` |
| `imnmx_nopred__RRR_RRR` *(ALT)* | `0x217` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra :Rb [!]:Pp` |
| `imnmx_nopred__RUR_RUR` *(ALT)* | `0x1c17` | `/FMT("S32"):fmt :Pu :Pv :Rd :Ra :URb [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `2` |
| `SIDL_NAME` | ``SIDL_NAMES@IMNMX_Ib`, ``SIDL_NAMES@IMNMX_Rb`, ``SIDL_NAMES@IMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`imnmx_64__RIR_RsIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:73] | `space` | 2 | *fmt |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [79:77] | `Pq` | 3 | `Pq` |
| [80:80] | `ftz` | 1 | Pq@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `imnmx_64__RIR_RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64__RIR_RsIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64__RIR_RsIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64__RIR_RsIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_64__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_64__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imnmx_64__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `imnmx_64__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imnmx_64__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_64__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imnmx_64__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `imnmx_64__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_64__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_64_nopred__RIR_RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64_nopred__RIR_RsIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64_nopred__RIR_RsIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64_nopred__RIR_RsIR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64_nopred__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_64_nopred__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_64_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64_nopred__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64_nopred__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imnmx_64_nopred__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `imnmx_64_nopred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imnmx_64_nopred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_64_nopred__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_64_nopred__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imnmx_64_nopred__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_64_nopred__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `imnmx_64_nopred__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imnmx_64_nopred__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `imnmx_64_nopred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_64_nopred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx__RIR_RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx__RIR_RsIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imnmx__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_nopred__RIR_RsIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_nopred__RIR_RsIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_nopred__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_nopred__RIR_RsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_nopred__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imnmx_nopred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imnmx_nopred__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imnmx_nopred__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imnmx_nopred__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imnmx_nopred__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imnmx_nopred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `imnmx_nopred__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
