# ISETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ISETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x20c`, `0x80c`, `0x1c0c`, **24 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer compare written to predicates.**  The `simple` alternate is `Pu = (Ra icmp Rb)`; the
full form adds a boolean op and a second output: `Pu = (Ra icmp Rb) bop Pp` and
`Pv = (~(Ra icmp Rb)) bop Pp` — the second output applies the operation to the **complement**
of the comparison, not to the raw comparison and not to `Pu`.

Fields (sm_120 names are placeholders): `icmp` in `dstfmt` [78:76] (`F`=0, `LT`=1, `EQ`=2,
`LE`=3, `GT`=4, `NE`=5, `GE`=6, `T`=7 — complement pairs are `7 - x`), the boolean op in
`iswzA` [75:74] (`AND`=0, `OR`=1, `XOR`=2), `fmt` [80]+[73], `/ex` in `e` [72], `Pu` [83:81],
`Pv` in `cop` [86:84], `Pp` [89:87] + `Pp@not` in `memdesc` [90]; the `EX` classes add `Pr`
[70:68] + `Pr@not` in `bval` [71].  There is no GPR destination (`IDEST_SIZE` = 0).

The dumped sm120 form has 24 CLASS: `{isetp, isetp_64} × {RRR, RsIR, RUR} × {full, simple} ×
{noEX, EX}`.  sm_120 adds **64-bit source pairs** (`isetp_64_*`, `MISALIGNED_REG_ERROR` on
`Ra`/`Rb`) and drops the sm_90 const-bank `0xa0c` (RCR) / `0x1a0c` (RCxR) shapes; the shared
opcodes `0x20c`/`0x80c`/`0x1c0c` (register/immediate/uniform) are also the sm_90 ones
([`sm90/instr/isetp.md`](../../sm90/instr/isetp.md), *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all eight `icmp` types, signed vs unsigned (`-1 < 5` true,
  `0xFFFFFFFF < 5` false) and the two-output form run in silicon; `Pv = (~cmp) bop Pp` was
  confirmed across 18 (bop, pp, raw) combinations, so `{Pu,Pv}` is not `bop(raw, Pp)` twice
  ([`test_isetp.py`](../../../tests/asm_construct/test_isetp.py) header).
- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `ISETP` on **ALU Lite**, whereas
  `PSETP`/`P2R`/`R2P` are ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Lite,
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md)).
- **RTX 5090** — predicate forwarding: 3 fine / 4 safe coarse to a selector or a `P2R` read,
  7 fine / 12 coarse to an instruction guard or CBU branch; only `Pu` was measured
  ([`alulite_latency.md`](../alulite_latency.md) § Predicate results).
- **RTX 5090** — a back-to-back `ISETP; P2R` burst returns the *previous* comparison unless the
  `P2R` carries stall 4 or more ([`test_isetp.py`](../../../tests/asm_construct/test_isetp.py)).
- **RTX 5090** — admission: `ISETP` is in the five-credit ALU-Lite group, not the ~3-credit
  register `IADD`/`MOV`/`SEL` class, and substituting it for `IADD` makes every mixed pair
  follow the shallow five-credit curve
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **Not measured**: the `isetp_64_*` forms, the `EX` third-predicate slot, and the sustained
  guard chain for an `ISETP` producer (the 5-vs-12 split was measured with `PLOP3`).

## sm_90 ↔ sm_120

Present in both dumps: **20** sm_90 CLASS variant(s) vs **24** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR_EX`, `RCR_RCR_noEX`, `RCxR_RCxR_EX`, `RCxR_RCxR_noEX`.

sm_90-only encodings: `0x1a0c`, `0xa0c`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/isetp.md`](../../sm90/instr/isetp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `ISETP` 9× |
| architecture note | [`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) | mentions `ISETP` 6× |
| architecture note | [`sm90/arch/usched_latency.md`](../../sm90/arch/usched_latency.md) | mentions `ISETP` 6× |
| test / probe | [`tests/asm_construct/test_isetp.py`](../../../tests/asm_construct/test_isetp.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_issue_to_use.py`](../../../tests/asm_construct/probe_fixed_issue_to_use.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_icache_capacity.py`](../../../tests/asm_construct/probe_icache_capacity.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `isetp_64__RRR_RRR_EX` | `0x20c` | `[/icmp] [/fmt] [/bop] [/ex] :Pu :Pv :Ra :Rb [!]:Pp [!]:Pr` |
| `isetp_64__RRR_RRR_noEX` | `0x20c` | `[/icmp] [/fmt] [/bop] :Pu :Pv :Ra :Rb [!]:Pp` |
| `isetp_64__RUR_RUR_EX` | `0x1c0c` | `[/icmp] [/fmt] [/bop] [/ex] :Pu :Pv :Ra :URb [!]:Pp [!]:Pr` |
| `isetp_64__RUR_RUR_noEX` | `0x1c0c` | `[/icmp] [/fmt] [/bop] :Pu :Pv :Ra :URb [!]:Pp` |
| `isetp_64__RsIR_RIR_EX` | `0x80c` | `[/icmp] [/fmt] [/bop] [/ex] :Pu :Pv :Ra *:Sb [!]:Pp [!]:Pr` |
| `isetp_64__RsIR_RIR_noEX` | `0x80c` | `[/icmp] [/fmt] [/bop] :Pu :Pv :Ra *:Sb [!]:Pp` |
| `isetp_64_simple__RRR_RRR_EX` *(ALT)* | `0x20c` | `[/icmp] [/fmt] [/ex] :Pu :Ra :Rb [!]:Pr` |
| `isetp_64_simple__RRR_RRR_noEX` *(ALT)* | `0x20c` | `[/icmp] [/fmt] :Pu :Ra :Rb` |
| `isetp_64_simple__RUR_RUR_EX` *(ALT)* | `0x1c0c` | `[/icmp] [/fmt] [/ex] :Pu :Ra :URb [!]:Pr` |
| `isetp_64_simple__RUR_RUR_noEX` *(ALT)* | `0x1c0c` | `[/icmp] [/fmt] :Pu :Ra :URb` |
| `isetp_64_simple__RsIR_RIR_EX` *(ALT)* | `0x80c` | `[/icmp] [/fmt] [/ex] :Pu :Ra *:Sb [!]:Pr` |
| `isetp_64_simple__RsIR_RIR_noEX` *(ALT)* | `0x80c` | `[/icmp] [/fmt] :Pu :Ra *:Sb` |
| `isetp__RRR_RRR_EX` | `0x20c` | `[/icmp] /FMT("S32"):fmt [/bop] [/ex] :Pu :Pv :Ra :Rb [!]:Pp [!]:Pr` |
| `isetp__RRR_RRR_noEX` | `0x20c` | `[/icmp] /FMT("S32"):fmt [/bop] :Pu :Pv :Ra :Rb [!]:Pp` |
| `isetp__RUR_RUR_EX` | `0x1c0c` | `[/icmp] /FMT("S32"):fmt [/bop] [/ex] :Pu :Pv :Ra :URb [!]:Pp [!]:Pr` |
| `isetp__RUR_RUR_noEX` | `0x1c0c` | `[/icmp] /FMT("S32"):fmt [/bop] :Pu :Pv :Ra :URb [!]:Pp` |
| `isetp__RsIR_RIR_EX` | `0x80c` | `[/icmp] /FMT("S32"):fmt [/bop] [/ex] :Pu :Pv :Ra *:Sb [!]:Pp [!]:Pr` |
| `isetp__RsIR_RIR_noEX` | `0x80c` | `[/icmp] /FMT("S32"):fmt [/bop] :Pu :Pv :Ra *:Sb [!]:Pp` |
| `isetp_simple__RRR_RRR_EX` *(ALT)* | `0x20c` | `[/icmp] /FMT("S32"):fmt [/ex] :Pu :Ra :Rb [!]:Pr` |
| `isetp_simple__RRR_RRR_noEX` *(ALT)* | `0x20c` | `[/icmp] /FMT("S32"):fmt :Pu :Ra :Rb` |
| `isetp_simple__RUR_RUR_EX` *(ALT)* | `0x1c0c` | `[/icmp] /FMT("S32"):fmt [/ex] :Pu :Ra :URb [!]:Pr` |
| `isetp_simple__RUR_RUR_noEX` *(ALT)* | `0x1c0c` | `[/icmp] /FMT("S32"):fmt :Pu :Ra :URb` |
| `isetp_simple__RsIR_RIR_EX` *(ALT)* | `0x80c` | `[/icmp] /FMT("S32"):fmt [/ex] :Pu :Ra *:Sb [!]:Pr` |
| `isetp_simple__RsIR_RIR_noEX` *(ALT)* | `0x80c` | `[/icmp] /FMT("S32"):fmt :Pu :Ra *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `32`, `64` |
| `ILABEL_Rb_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `2` |
| `SIDL_NAME` | ``SIDL_NAMES@ISETP_Imm`, ``SIDL_NAMES@ISETP_Rb`, ``SIDL_NAMES@ISETP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`isetp_64__RRR_RRR_EX`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [78:76] | `dstfmt` | 3 | `icmp` |
| [80:80]+[73:73] | `fmt` | 2 | *fmt |
| [75:74] | `iswzA` | 2 | `bop` |
| [72:72] | `e` | 1 | *ex |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [70:68] | `Pr` | 3 | `Pr` |
| [71:71] | `bval` | 1 | Pr@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_8(batch_t,usched_info,reuse_src_a,reuse_src_b) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `isetp_64__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RRR_RRR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_64__RRR_RRR_EX` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `isetp_64__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_64__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RRR_RRR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_64__RRR_RRR_noEX` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `isetp_64__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_64__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RUR_RUR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RUR_RUR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RUR_RUR_EX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_64__RUR_RUR_EX` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `isetp_64__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RUR_RUR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RUR_RUR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RUR_RUR_noEX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_64__RUR_RUR_noEX` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `isetp_64__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RsIR_RIR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RsIR_RIR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp_64__RsIR_RIR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64__RsIR_RIR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RRR_RRR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_64_simple__RRR_RRR_EX` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `isetp_64_simple__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_64_simple__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RRR_RRR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_64_simple__RRR_RRR_noEX` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `isetp_64_simple__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_64_simple__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RUR_RUR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RUR_RUR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RUR_RUR_EX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_64_simple__RUR_RUR_EX` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `isetp_64_simple__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64_simple__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RUR_RUR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RUR_RUR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RUR_RUR_noEX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_64_simple__RUR_RUR_noEX` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `isetp_64_simple__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64_simple__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RsIR_RIR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RsIR_RIR_EX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64_simple__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_64_simple__RsIR_RIR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_64_simple__RsIR_RIR_noEX` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `isetp_64_simple__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_64_simple__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RUR_RUR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RUR_RUR_EX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RUR_RUR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RUR_RUR_noEX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RsIR_RIR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `isetp__RsIR_RIR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RRR_RRR_EX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_simple__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_simple__RRR_RRR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RRR_RRR_noEX` | `OOR_REG_ERROR` | Register Rb is out of range |
| `isetp_simple__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `isetp_simple__RRR_RRR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RUR_RUR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RUR_RUR_EX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_simple__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_simple__RUR_RUR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RUR_RUR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RUR_RUR_noEX` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `isetp_simple__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_simple__RUR_RUR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RsIR_RIR_EX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_simple__RsIR_RIR_EX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `isetp_simple__RsIR_RIR_noEX` | `OOR_REG_ERROR` | Register Ra is out of range |
| `isetp_simple__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `isetp_simple__RsIR_RIR_noEX` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
