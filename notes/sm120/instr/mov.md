# MOV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MOV` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x202`, `0x402`, `0x802`, `0x1478`, `0x1878`, `0x1c02`, `0x1c78`, **10 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Move into a GPR.**  `Rd = Rb`, `Rd = imm32`, `Rd = URb`, and — through the indexed-RF classes — `Rd = R[URb]` /
`R[URd] = <source>`.  In `R[URx]` the uniform register holds the *number* of the GPR to touch, not the value being
moved, so both a dynamic read (`MOV Rd, R[URb]`) and a dynamic write (`MOV R[URd], Rb|imm|constant`) exist.  `wmsk`
(`PixMaskU04`, [75:72], default 15) is the 4-channel write mask carried by every variant.

The sm_120 dump has **10 CLASS**: the 32-bit `mov__RR`/`mov__RI`/`mov__RU` (`0x202`, `0x802`, `0x1c02`), the 64-bit
register-pair `mov_64__RR`/`mov_64__RU` (64-bit `IDEST_SIZE`/`ILABEL_Rb_SIZE` plus `MISALIGNED_REG_ERROR`), the
64-bit immediate `mov_imm64_` (`UImm(64)`), the three `indexedRF` shapes (`0x1478`, `0x1878`, `0x1c78`) and
`mov_nonconformity__RU` (`/SPILLONLY`, `spin` bit [88] driven by `nonconformity`).  Against the sm_90 set this drops
the const-bank `mov__RC`/`mov__RCx` and the constant-source `mov_indexedRF_IRFd__Cb`, and adds the 64-bit and
nonconformity shapes ([`sm90/instr/mov.md`](../../sm90/instr/mov.md) § Variant overview, § Key features).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — indexed-RF executes in both directions (`MOV R50, R[UR4]`, `MOV R[UR5], R16`,
  `MOV R[UR4], 0x76543210`), so the UR is a selector and not moved data ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Meaning and supported forms).
- **RTX 5090** — indexed costs nothing measurable: direct versus indexed MOV, read and write directions, take
  517/1029/2053/4101 clocks for 256/512/1024/2048 instructions in *both* cases, and NCU reports 2178 ALU
  instructions, zero uniform-pipe instructions, zero math/MIO/dispatch throttle and 602 `wait` for both
  2048-instruction runs ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § No additional visible execution resource).
- **RTX 5090** — the indexed selector is snapshotted at issue: after `UMOV UR4,44`, gaps 0–1 still select the old GPR
  group and gap 2 the new one, while a plain `IADD3` consuming UR4 sees the new value at gap 0; overwriting UR4 after
  the indexed MOV is issued never changes the GPR it touched, even at gap 0
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Selector sampling and forwarding).
- **RTX 5090** — dynamic leaf is **ALU Lite**, the ALU subpipe of physical Shared FMA Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Measured catalog); as a producer, an ALU-Lite and
  an FMA-Lite consumer see the value at gap 2, an ALU-Heavy `IADD3` consumer at 3 fine / **4 safe coarse**, gap 1
  reads the old destination, and an underscheduled `MOV -> IADD3` can instead return launch/residue garbage
  ([`alulite_latency.md`](../alulite_latency.md) § GPR results).
- **RTX 5090** — `MOV.64` as an LDG address producer forwards at `minG=1` against a spec 6, and a `MOV R,UR` consumer
  sees a `UIADD3`-written UR at `minG=3` and a `UMOV`-written one at `minG=1`
  ([`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) § Updated sm120 forwarding taxonomy).
- **RTX 5090** — admission: register `MOV` is in the `IADD`/`MOV`/`SEL` class with only about **3** effective
  outstanding operations alone (curve `47,49,51,54,58,62,…`), not the 5-credit class of its immediate sibling
  `MOV32I` ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090 (GB202, sm_120)** — `MOV.64 {R12,R13}, RZ` clears both destination words with
  a nonzero R0 ([SRZ and RZ probe](../../../tests/asm_construct/test_cs2r.py)).
  The [BF16 experiment](../../../experiments/sm120_schedule/bf16-zero-pairs-results.md)
  compares this form against `CS2R` with the same allocation.
- Measurements of `mov_imm64_`, `mov_nonconformity__RU` and a sustained MOV issue-to-use
  recurrence remain open on sm_120.
- **RTX 5090 (GB202, sm_120)** — `MOV.64` verified for both GPR-pair and uniform-register-pair (`UR`) sources ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **10** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `mov_imm64_`.

sm_90-only operand shapes (absent on sm_120): `Cb`, `RC`, `RCx`.

Encodings/opcodes added on sm_120: `0x402`.

sm_90-only encodings: `0x1a02`, `0x1a78`, `0xa02`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/mov.md`](../../sm90/instr/mov.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `MOV` 11× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `MOV` 10× |
| architecture note | [`indexed_rf_topology.md`](../indexed_rf_topology.md) | mentions `MOV` 9× |
| test / probe | [`tests/asm_construct/probe_mov_indexed_rf.py`](../../../tests/asm_construct/probe_mov_indexed_rf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm120_mov_reuse.py`](../../../tests/asm_construct/probe_sm120_mov_reuse.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_mov_indexed_rf.py`](../../../tests/asm_construct/test_mov_indexed_rf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `mov_64__RR` | `0x202` | `[/size] :Rd :Rb` |
| `mov_64__RU` | `0x1c02` | `[/size] :Rd :URb` |
| `mov__RI` | `0x802` | `:Rd *:Sb *:PixMaskU04` |
| `mov__RR` | `0x202` | `:Rd :Rb *:PixMaskU04` |
| `mov__RU` | `0x1c02` | `:Rd :URb *:PixMaskU04` |
| `mov_imm64_` | `0x402` | `[/size] :Rd *:Sb` |
| `mov_indexedRF_IRFd__Ib` | `0x1878` | `RF:indexURd[:URd] *:Sb *:PixMaskU04` |
| `mov_indexedRF_IRFd__Rb` | `0x1478` | `RF:indexURd[:URd] :Rb *:PixMaskU04` |
| `mov_indexedRF_Rd_` | `0x1c78` | `:Rd RF:indexURb[:URb] *:PixMaskU04` |
| `mov_nonconformity__RU` | `0x1c02` | `[/nonconformity] :Rd :URb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_INDEX_RF_SIZE` | `32` |
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_INDEX_RF_SIZE` | `32` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MASK_INSTR_PREDICATE` | `(1)` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `2` |
| `SIDL_NAME` | ``SIDL_NAMES@MOV_IRFb`, ``SIDL_NAMES@MOV_IRFd_Ib`, ``SIDL_NAMES@MOV_IRFd_Rb`, ``SIDL_NAMES@MOV_Imm`, ``SIDL_NAMES@MOV_Imm64`, … (+2) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`mov_64__RR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | *size |
| [88:88] | `spin` | 1 | *0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [39:32] | `Rb` | 8 | `Rb` |
| [75:72] | `wmsk` | 4 | *15 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `mov_64__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov_64__RR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mov_64__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mov_64__RR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `mov_64__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `mov_64__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `mov_64__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov_64__RU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mov_64__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mov_64__RU` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `mov_64__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mov__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `mov__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `mov__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mov__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov_imm64_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov_imm64_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `mov_imm64_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov_indexedRF_IRFd__Ib` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `mov_indexedRF_IRFd__Ib` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov_indexedRF_IRFd__Rb` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `mov_indexedRF_IRFd__Rb` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mov_indexedRF_IRFd__Rb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `mov_indexedRF_IRFd__Rb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `mov_indexedRF_Rd_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov_indexedRF_Rd_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `mov_indexedRF_Rd_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mov_nonconformity__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mov_nonconformity__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mov_nonconformity__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
