# IMAD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`IMAD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x224`, `0x225`, `0x227`, `0x424`, `0x824`, `0x825`, `0x827`, `0x1c24`, `0x1c25`, `0x1c27`, `0x1e24`, `0x1e25`, `0x1e27`, **52 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Integer multiply-add:** `Rd = (Ra × Rb) + Rc` in three width modes plus an extended-precision overlay
([`sm90/instr/imad.md`](../../sm90/instr/imad.md) § Variant overview):

- **LO** — `Rd = low32((Ra × Rb) + Rc)`, no predicate output.
- **WIDE** — `{Rd+1,Rd} = s32_32(Ra) × s32_32(Rb) + s64(Rc,Rc+1)`, `Pu` = carry, `Rd`/`Rc` even-aligned (`MISALIGNED_REG_ERROR`); **HI** — `Rd = high32((Ra × Rb) + s64(Rc,Rc+1))`, `Pu` = carry, 64-bit `Rc`, 32-bit `IDEST_SIZE`.
- **`.X`** — `IMAD.X Rd, Ra, Rb, [~]Rc, [!]Pp`: explicit carry-in/out `Pp` with the one's-complement `~Rc` replacing the plain negate `-Rc`; available on all three widths.

`fmt` (bit [73]) selects U32/S32 (the dump's default is `S32`) and bit [75] is the `Rc` negate.  The sm_120 dump has 52 CLASS: the
shapes `RRR`, `RRsI` (immediate addend, LO only), `RUR` (UR multiplier), `RRU` (UR addend), `RsIR` (immediate multiplier) in LO/WIDE/HI/X
plus the `nopseudo_opcode` aliases — and **no** constant-bank shape: the sm_90 `RCR`, `RCxR`, `RRC` and `RRCx` forms are absent from
sm_120.

## Measured behaviour

- **sm_120 compiler scheduling, WIDE as consumer.** In adjacent, wait-free pairs emitted by ptxas 13.1.115 and 13.4.59, an IMAD.LO or FFMA result feeding only the high word of the WIDE addend (`Rc.high`) gets an encoded gap of 2. Feeding only `Rc.low` gets 4. For IADD or LOP3.LUT producers the corresponding gaps are 3 and 5. If the new high word also feeds the multiplicand `Ra`, the gaps return to 4 and 5 respectively. A single WIDE in straight-line PTX suffices. These are compiler choices; performance and correctness measurements for WIDE as a producer are given below. [One-shot PTX experiment and operand checks](../cublas_fixed_raw_schedule_zh.md#wide-one-shot)
- **RTX 5090 (GB202, sm_120)** — despite the dump's `fmalighter_pipe` label, `IMAD` executes on the FMA-Heavy leaf: in a 256-instruction
  stream IMAD.LO, IMAD.HI and IMAD.WIDE each add exactly 256 to `smsp__inst_executed_pipe_fmaheavy_subpipe_fmaheavy` and nothing to ALU
  Heavy/Lite or FMA Lite.  The width mode changes occupancy *inside* that leaf — a 1024-operation stream measures IMAD.LO 2.077
  clocks/instruction and IMAD.HI/IMAD.WIDE 4.074, or 2.075 / 4.073 with every source slot reusable, so the twofold HI/WIDE cost is not
  late RF collection ([`../gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Official Heavy/Lite hierarchy;
  [`../subcore_compute_conflict.md`](../subcore_compute_conflict.md) § extended probe).
- **RTX 5090** — LO forwarding: gap 2 for ALU Lite, FMA Lite and FMA Heavy, 3 fine / 4 coarse for ALU Heavy.  An underscheduled ALU-Heavy
  consumer sees `Ra` itself at gap 2 (2 in that experiment) rather than the product, while the architectural result is `0x3f800000`.
  WIDE low is earlier than LO (1 for the Lite/FMA leaves, final at 2 for ALU Heavy, `Ra` at 1); WIDE high and IMAD.HI reach the Lite/FMA
  leaves at 2 and ALU Heavy at 3 fine / 4 coarse ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § Ordinary 32-bit result,
  § HI/WIDE GPR outputs).
- **RTX 5090** — the WIDE/HI `Pu` carry reaches an ALU-Lite selector and `P2R` at 3 fine / 4 safe, but an effective guard and a CBU branch
  only at 7 fine / 12 safe ([`../fmaheavy_latency.md`](../fmaheavy_latency.md) § `Pu` predicate output).
- **RTX 5090** — sustained (all issue phases) rather than isolated: IMAD LO needs nominal gap 4 (≈4.04 clocks); `IMAD.WIDE` initiation
  ≈4 clocks while a WIDE low→next WIDE dependency is ≈7.01 clocks; an `IMAD.HI` result reaches the next HI's `Rc.high` at ≈4.03 clocks but
  the next HI's `Ra` only at ≈9.02 clocks/op (the other extrapolation pair gives ≈9.01).  Effective FMA-Heavy admission is about 12
  outstanding operations per subcore, IMAD.LO a named representative
  ([`../fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § 普通 fixed scalar 结果, § `IMAD.WIDE`,
  § `IMAD.HI` 的 Rc-high 路径; [`../fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — `IMAD.X`, `IMAD.WIDE.X` and `IMAD.HI.X` do execute, `~Rc` computing `low32(Ra*Rb + ~Rc)` with `Pp` the carry-out; ptxas
  never emits the X form on sm_120, it builds `IMAD.WIDE.U32` + `IADD3.X` chains instead
  ([`../../../tests/asm_construct/test_imad_x.py`](../../../tests/asm_construct/test_imad_x.py)).
- **H100 (sm_90)** — the same split: IMAD/IMUL run 2.01 clocks/instruction and IMAD.WIDE/IMAD.HI 4.01, the latter read as a 64-bit
  product path of two passes ([`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).

## sm_90 ↔ sm_120

Present in both dumps: **100** sm_90 CLASS variant(s) vs **52** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x1624`, `0x1625`, `0x1627`, `0x1a24`, `0x1a25`, `0x1a27`, `0x624`, `0x625`, `0x627`, `0xa24`, `0xa25`, `0xa27`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/imad.md`](../../sm90/instr/imad.md) | the mnemonic's authoritative measured-behaviour note; sections: § Empirical confirmation (sm_90, CUDA 13.1, libcublas + hand-crafted kernels) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm80/scalar_math_pipelines.md`](../../sm80/scalar_math_pipelines.md) | mentions `IMAD` 30× |
| architecture note | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | mentions `IMAD` 27× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `IMAD` 23× |
| test / probe | [`tests/asm_construct/probe_alu_to_imad_raw.py`](../../../tests/asm_construct/probe_alu_to_imad_raw.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_imad_admission_operands.py`](../../../tests/asm_construct/probe_imad_admission_operands.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_imad_admission_war.py`](../../../tests/asm_construct/probe_imad_admission_war.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_imad_operand_raw.py`](../../../tests/asm_construct/probe_imad_operand_raw.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `imad__RRR_RRR` | `0x224` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :Rb [-] :Rc` |
| `imad__RRU_RRU` | `0x1e24` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :Rb [-] :URc` |
| `imad__RRsI_RRI` | `0x424` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :Rb *:Sc` |
| `imad__RUR_RUR` | `0x1c24` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra :URb [-] :Rc` |
| `imad__RsIR_RIR` | `0x824` | `/LOOnly("LO"):wide /FMT("S32"):fmt :Rd :Ra *:Sb [-] :Rc` |
| `imad_hi__RRR_RRR` | `0x227` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :Rc` |
| `imad_hi__RRU_RRU` | `0x1e27` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :URc` |
| `imad_hi__RUR_RUR` | `0x1c27` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :URb [-] :Rc` |
| `imad_hi__RsIR_RIR` | `0x827` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra *:Sb [-] :Rc` |
| `imad_hi_pseudo__RRR_RRR` *(ALT)* | `0x227` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :Rc` |
| `imad_hi_pseudo__RRU_RRU` *(ALT)* | `0x1e27` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :URc` |
| `imad_hi_pseudo__RUR_RUR` *(ALT)* | `0x1c27` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :URb [-] :Rc` |
| `imad_hi_pseudo__RsIR_RIR` *(ALT)* | `0x827` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra *:Sb [-] :Rc` |
| `imad_hi_x__RRR_RRR` | `0x227` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_hi_x__RRU_RRU` | `0x1e27` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :URc [!]:Pp` |
| `imad_hi_x__RUR_RUR` | `0x1c27` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :URb [~] :Rc [!]:Pp` |
| `imad_hi_x__RsIR_RIR` | `0x827` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra *:Sb [~] :Rc [!]:Pp` |
| `imad_hi_x_pseudo__RRR_RRR` *(ALT)* | `0x227` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_hi_x_pseudo__RRU_RRU` *(ALT)* | `0x1e27` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :URc [!]:Pp` |
| `imad_hi_x_pseudo__RUR_RUR` *(ALT)* | `0x1c27` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :URb [~] :Rc [!]:Pp` |
| `imad_hi_x_pseudo__RsIR_RIR` *(ALT)* | `0x827` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra *:Sb [~] :Rc [!]:Pp` |
| `imad_pseudo__RRR_RRR` *(ALT)* | `0x224` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Ra :Rb [-] :Rc FORMAT_ALIAS pseudo_opcode = PSEUDO_OPCODE1:GetPseudoOpRRR(Ra Rb)` |
| `imad_pseudo__RRU_RRU` *(ALT)* | `0x1e24` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Ra :Rb [-] :URc` |
| `imad_pseudo__RRsI_RRI` *(ALT)* | `0x424` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Ra :Rb *:Sc FORMAT_ALIAS pseudo_opcode = PSEUDO_OPCODE1:GetPseudoOpRRI(Ra Rb Sc)` |
| `imad_pseudo__RUR_RUR` *(ALT)* | `0x1c24` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Ra :URb [-] :Rc` |
| `imad_pseudo__RsIR_RIR` *(ALT)* | `0x824` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Ra *:Sb [-] :Rc FORMAT_ALIAS pseudo_opcode = PSEUDO_OPCODE1:GetPseudoOpRIR(Ra Sb Rc)` |
| `imad_wide__RRR_RRR` | `0x225` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :Rc` |
| `imad_wide__RRU_RRU` | `0x1e25` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :URc` |
| `imad_wide__RUR_RUR` | `0x1c25` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra :URb [-] :Rc` |
| `imad_wide__RsIR_RIR` | `0x825` | `[/wide] /FMT("S32"):fmt :Rd :Pu :Ra *:Sb [-] :Rc` |
| `imad_wide_pseudo__RRR_RRR` *(ALT)* | `0x225` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :Rc` |
| `imad_wide_pseudo__RRU_RRU` *(ALT)* | `0x1e25` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :Rb [-] :URc` |
| `imad_wide_pseudo__RUR_RUR` *(ALT)* | `0x1c25` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra :URb [-] :Rc` |
| `imad_wide_pseudo__RsIR_RIR` *(ALT)* | `0x825` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt :Rd :Pu :Ra *:Sb [-] :Rc` |
| `imad_wide_x__RRR_RRR` | `0x225` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_wide_x__RRU_RRU` | `0x1e25` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :URc [!]:Pp` |
| `imad_wide_x__RUR_RUR` | `0x1c25` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra :URb [~] :Rc [!]:Pp` |
| `imad_wide_x__RsIR_RIR` | `0x825` | `[/wide] /FMT("S32"):fmt [/X] :Rd :Pu :Ra *:Sb [~] :Rc [!]:Pp` |
| `imad_wide_x_pseudo__RRR_RRR` *(ALT)* | `0x225` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_wide_x_pseudo__RRU_RRU` *(ALT)* | `0x1e25` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :Rb [~] :URc [!]:Pp` |
| `imad_wide_x_pseudo__RUR_RUR` *(ALT)* | `0x1c25` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra :URb [~] :Rc [!]:Pp` |
| `imad_wide_x_pseudo__RsIR_RIR` *(ALT)* | `0x825` | `[/wide] /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Pu :Ra *:Sb [~] :Rc [!]:Pp` |
| `imad_x__RRR_RRR` | `0x224` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :Rd :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_x__RRU_RRU` | `0x1e24` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :Rd :Ra :Rb [~] :URc [!]:Pp` |
| `imad_x__RRsI_RRI` | `0x424` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :Rd :Ra :Rb *:Sc [!]:Pp` |
| `imad_x__RUR_RUR` | `0x1c24` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :Rd :Ra :URb [~] :Rc [!]:Pp` |
| `imad_x__RsIR_RIR` | `0x824` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :Rd :Ra *:Sb [~] :Rc [!]:Pp` |
| `imad_x_pseudo__RRR_RRR` *(ALT)* | `0x224` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Ra :Rb [~] :Rc [!]:Pp` |
| `imad_x_pseudo__RRU_RRU` *(ALT)* | `0x1e24` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Ra :Rb [~] :URc [!]:Pp` |
| `imad_x_pseudo__RRsI_RRI` *(ALT)* | `0x424` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Ra :Rb *:Sc [!]:Pp` |
| `imad_x_pseudo__RUR_RUR` *(ALT)* | `0x1c24` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Ra :URb [~] :Rc [!]:Pp` |
| `imad_x_pseudo__RsIR_RIR` *(ALT)* | `0x824` | `/LOOnly("LO"):wide /PSEUDO_OPCODE("nopseudo_opcode"):pseudo_opcode /FMT("S32"):fmt [/X] :Rd :Ra *:Sb [~] :Rc [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@IMAD_HI_Imm_Rc`, ``SIDL_NAMES@IMAD_HI_Rb_Rc`, ``SIDL_NAMES@IMAD_HI_Rb_URc`, ``SIDL_NAMES@IMAD_HI_URb_Rc`, ``SIDL_NAMES@IMAD_Imm_Rc`, … (+8) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`imad__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | *7 |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [75:75] | `sz` | 1 | Rc@negate |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_7(batch_t,usched_info,reuse_src_a,reuse_src_b,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `imad__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad__RRsI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad__RRsI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad__RRsI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_hi__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_hi__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_hi__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_hi__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_hi__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_hi_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_hi_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_hi_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_hi_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_hi_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_hi_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_x__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_hi_x__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_hi_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_hi_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_hi_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_hi_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_hi_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_hi_x_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_hi_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_hi_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_hi_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_hi_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_hi_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_hi_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_hi_x_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_hi_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_hi_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_pseudo__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_pseudo__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_wide__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_wide__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_wide__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_wide__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_wide__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_wide_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_wide_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_wide_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_wide_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_wide_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_wide_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_x__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_wide_x__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_wide_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_wide_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_wide_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x_pseudo__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_wide_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_wide_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_wide_x_pseudo__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `imad_wide_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_wide_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_wide_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x_pseudo__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_wide_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_wide_x_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `imad_wide_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_wide_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_wide_x_pseudo__RsIR_RIR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `imad_wide_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_wide_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_x__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_x__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x__RRsI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x__RRsI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x__RRsI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_x__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_x__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_x__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_x__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x_pseudo__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `imad_x_pseudo__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x_pseudo__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `imad_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_x_pseudo__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x_pseudo__RRsI_RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `imad_x_pseudo__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `imad_x_pseudo__RRsI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `imad_x_pseudo__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_x_pseudo__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `imad_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `imad_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `imad_x_pseudo__RsIR_RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `imad_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `imad_x_pseudo__RsIR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
