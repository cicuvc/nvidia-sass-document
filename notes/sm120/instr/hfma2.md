# HFMA2 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`HFMA2` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x231`, `0x431`, `0x831`, `0x1c31`, `0x1e31`, **30 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Packed FP16x2 fused multiply-add:** `Rd.h0 = Ra.h0 * Rb.h0 + Rc.h0` and the same on the `.h1`
halfwords — two independent binary16 FMAs on packed register pairs.  Every source takes
negate/absolute and its own halfword swizzle: `iswzA` on `Ra`, `iswzB` on `Rb`, `iswzC` on `Rc`.
`H0_H0`/`H1_H1` broadcast the named halfword to both output lanes, `H1_H0` passes them through.
`ofmt` allows `F16_V2`/`BF16_V2` only — `.F32` is illegal on HFMA2, and `BF16_V2` forbids
`.FMZ`/`.FTZ`/`.SAT`.  `.SAT` applies standard PTX/IEEE floating-point unit-interval saturation
`clamp(x, 0.0, 1.0)` per lane (`NaN → +0.0`, `-∞ → +0.0`, `+∞ → 1.0`).

Two ALT families reuse the opcode: `HFMA2.MMA` keeps the arithmetic but forces all three ISWZ
fields to `H1_H0`, narrows `ofmt` to `F16_V2`/`BF16_V2` and uses the `FMZ_hfma2` flush enum (no
`OOB`); the `relu` families replace `sat` with `RELU` and add a per-lane activation predicate.

The sm_120 dump carries `RRR` 0x231, `Sc`-immediate `RRI` 0x431, `Sb`-immediate `RIR` 0x831,
uniform-read `RUR` 0x1c31 and uniform-`C` `RRU` 0x1e31, each with a `fixed` ALT CLASS (30 CLASS);
the sm_90 const-bank forms `RRC` 0x631, `RCR` 0xa31, `RCxR` 0x1631, `RRCx` 0x1a31 are absent.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — per-lane FMA and every sign modifier verified in a hand-built
  RRR encoding ([`test_hfma2.py`](../../../tests/asm_construct/test_hfma2.py)): the distinct-lane
  case `(2,5)*(3,2)+(1,1) = (7,11)` is exact, and `-Ra`, `-Rb`, `-Rc`, `|Ra|`, `|Rb|`, `-|Ra|` all
  give the expected signed FMA (`-2*3+1=-5`, `2*3-1=5`, `|-2|*3+1=7`) — see
  [`sm90/instr/hfma2.md`](../../sm90/instr/hfma2.md) § Verified: semantics verified (SM120).
- **RTX 5090** — `.FTZ`/`.FMZ` flush denormal inputs (`denorm×2+1 → 1.0`); `.RELU` is
  `max(0, Ra*Rb+Rc)` per lane (`2*3−10 → 0`, `2*3+1 → 7`); overflow is genuine fp16 overflow
  after an fp32 intermediate — `65500*1+1 = 65504`, while `1000*100+1 = inf`.
- **RTX 5090 (GB202, sm_120)** — `.SAT` is standard unit-interval clamping `clamp(x, 0.0, 1.0)`
  per lane: `(-0.5, 0.25) → (0.0, 0.25)`, `(0.5, 0.75) → (0.5, 0.75)`, `(1.0, 1.5) → (1.0, 1.0)`,
  `(NaN, -inf) → (0.0, 0.0)` (retracting the earlier "broken `.SAT`" claim, which only tested
  values outside `[0.0, 1.0]`;
  [`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090** — the ISWZ swizzles are per-operand broadcasts.  With `a=(2,5) b=(3,7) c=(1,4)`
  the baseline is `(7, 39)`, `Ra.H0_H0 → (7, 18)`, `Ra.H1_H1 → (16, 39)`, `Rb.H1_H1 → (15, 39)`,
  `Rc.H0_H0 → (7, 36)`, and all three operands combine.  `iswzB=F32` and `H0_NH1` reach
  `CUDA_ERROR_ILLEGAL_INSTRUCTION` on this part.
- **RTX 5090** — the pipe is *coupled*: each HFMA2 increments `fmalite` **and** `fmaheavy` and
  stays at `2.00` clocks/instruction after a reuse leaves only `1E+1O` sources, so `0.5` inst/clock
  is an admission limit ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) §
  Source-bank controls); the result still reaches ALU Lite, ALU Heavy, FMA Lite and FMA Heavy all
  at t+2, with gap 1 reading the settled old destination
  ([`fp16_latency.md`](../fp16_latency.md) § Ordinary register forms).

## sm_90 ↔ sm_120

Present in both dumps: **18** sm_90 CLASS variant(s) vs **30** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR`, `RCxR`, `RRC`, `RRCx`.

sm_90-only encodings: `0x1631`, `0x1a31`, `0x631`, `0xa31`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/hfma2.md`](../../sm90/instr/hfma2.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified: semantics verified (SM120, clean hand-built ELF, 2026-08), § Verified: ISWZ lane swizzles verified (SM120, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `HFMA2` 23× |
| architecture note | [`sm90/arch/h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) | mentions `HFMA2` 14× |
| architecture note | [`sm100/arch/b200_fixed_admission_depth.md`](../../sm100/arch/b200_fixed_admission_depth.md) | mentions `HFMA2` 13× |
| decoder | [`tools/decode_hfma2.py`](../../../tools/decode_hfma2.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_hfma2.py`](../../../tests/asm_construct/test_hfma2.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_hfma2_iswz.py`](../../../tests/asm_construct/test_hfma2_iswz.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fp16_latency.py`](../../../tests/asm_construct/probe_fp16_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_admission_depth.py`](../../../tests/asm_construct/probe_scalar_admission_depth.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `hfma2__RIR` | `0x831` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2__RRI` | `0x431` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B :Sc :Sc1` |
| `hfma2__RRR` | `0x231` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2__RRU` | `0x1e31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hfma2__RUR` | `0x1c31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2_fixed__RIR` *(ALT)* | `0x831` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2_fixed__RRI` *(ALT)* | `0x431` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B :Sc :Sc1` |
| `hfma2_fixed__RRR` *(ALT)* | `0x231` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2_fixed__RRU` *(ALT)* | `0x1e31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C` |
| `hfma2_fixed__RUR` *(ALT)* | `0x1c31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC` |
| `hfma2_mma__RIR` *(ALT)* | `0x831` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 :Sb :Sb1 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0` |
| `hfma2_mma__RRI` *(ALT)* | `0x431` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzC_as_B_forced_H1_H0 :Sc :Sc1` |
| `hfma2_mma__RRR` *(ALT)* | `0x231` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzB_forced_H1_H0 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0` |
| `hfma2_mma__RRU` *(ALT)* | `0x1e31` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzC_as_B_forced_H1_H0 [-] [||] :URc /NONE("nonone"):iswzB_as_C_forced_H1_H0` |
| `hfma2_mma__RUR` *(ALT)* | `0x1c31` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):satrelu :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :URb /NONE("nonone"):iswzB_forced_H1_H0 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0` |
| `hfma2_mma_relu__RIR` *(ALT)* | `0x831` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz [/satrelu] :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 :Sb :Sb1 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0 [!]:Pp` |
| `hfma2_mma_relu__RRI` *(ALT)* | `0x431` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz [/satrelu] :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzC_as_B_forced_H1_H0 :Sc :Sc1 [!]:Pp` |
| `hfma2_mma_relu__RRR` *(ALT)* | `0x231` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz [/satrelu] :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzB_forced_H1_H0 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0 [!]:Pp` |
| `hfma2_mma_relu__RRU` *(ALT)* | `0x1e31` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz [/satrelu] :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :Rb /NONE("nonone"):iswzC_as_B_forced_H1_H0 [-] [||] :URc /NONE("nonone"):iswzB_as_C_forced_H1_H0 [!]:Pp` |
| `hfma2_mma_relu__RUR` *(ALT)* | `0x1c31` | `[/MMA] /OFMT_F16_V2_BF16_V2("F16_V2"):ofmt /FMZ_hfma2("nofmz_hfma2"):fmz [/satrelu] :Rd [-] [||] :Ra /NONE("nonone"):iswzA_forced_H1_H0 [-] [||] :URb /NONE("nonone"):iswzB_forced_H1_H0 [-] [||] :Rc /NONE("nonone"):iswzC_forced_H1_H0 [!]:Pp` |
| `hfma2_relu__RIR` | `0x831` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |
| `hfma2_relu__RRI` | `0x431` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B :Sc :Sc1 [!]:Pp` |
| `hfma2_relu__RRR` | `0x231` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |
| `hfma2_relu__RRU` | `0x1e31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hfma2_relu__RUR` | `0x1c31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |
| `hfma2_relu_fixed__RIR` *(ALT)* | `0x831` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA :Sb :Sb1 [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |
| `hfma2_relu_fixed__RRI` *(ALT)* | `0x431` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B :Sc :Sc1 [!]:Pp` |
| `hfma2_relu_fixed__RRR` *(ALT)* | `0x231` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |
| `hfma2_relu_fixed__RRU` *(ALT)* | `0x1e31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :Rb /ISWZB("H1_H0"):iswzC_as_B [-] [||] :URc /ISWZA("H1_H0"):iswzB_as_C [!]:Pp` |
| `hfma2_relu_fixed__RUR` *(ALT)* | `0x1c31` | `/OFMT("F16_V2"):ofmt /FMZ("nofmz"):fmz [/satrelu] :Rd [-] [||] :Ra /ISWZA("H1_H0"):iswzA [-] [||] :URb /ISWZB("H1_H0"):iswzB [-] [||] :Rc /ISWZA("H1_H0"):iswzC [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@HFMA2_Imm_Rc`, ``SIDL_NAMES@HFMA2_Rb_Imm`, ``SIDL_NAMES@HFMA2_Rb_Rc`, ``SIDL_NAMES@HFMA2_Rb_URc`, ``SIDL_NAMES@HFMA2_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`hfma2__RIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:85]+[78:78] | `ofmt` | 2 | `ofmt` |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [79:79]+[77:77] | `satrelu` | 2 | *satrelu |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [75:74] | `iswzA` | 2 | `iswzA` |
| [63:48] | `Sc` | 16 | Sb convertFloatType(ofmt == `OFMT@BF16_V2, E8M7Imm, F16Imm) |
| [47:32] | `Sb` | 16 | Sb1 convertFloatType(ofmt == `OFMT@BF16_V2, E8M7Imm, F16Imm) |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [83:83] | `nottid0` | 1 | Rc@absolute |
| [84:84] | `clear` | 1 | Rc@negate |
| [82:81] | `iswzC` | 2 | `iswzC` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_fixed__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_fixed__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_fixed__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_fixed__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_fixed__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_fixed__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_fixed__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_fixed__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_fixed__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_fixed__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_fixed__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_fixed__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_fixed__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_fixed__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_fixed__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_fixed__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_fixed__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_fixed__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2_mma__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .SAT may not be specified) |
| `hfma2_mma_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma_relu__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma_relu__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma_relu__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma_relu__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_mma_relu__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma_relu__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma_relu__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma_relu__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma_relu__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_mma_relu__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma_relu__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma_relu__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma_relu__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma_relu__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma_relu__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2_mma_relu__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma_relu__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma_relu__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma_relu__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_mma_relu__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2_mma_relu__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_mma_relu__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_mma_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_mma_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `hfma2_mma_relu__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_mma_relu__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_mma_relu__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2_mma_relu__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_mma_relu__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_mma_relu__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_mma_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_relu__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_relu__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_relu__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzA cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzB cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then .iswzC cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu_fixed__RIR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu_fixed__RIR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu_fixed__RIR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu_fixed__RIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu_fixed__RRI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu_fixed__RRI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu_fixed__RRI` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu_fixed__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu_fixed__RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu_fixed__RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu_fixed__RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_relu_fixed__RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b, reuse_src_c |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu_fixed__RRR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu_fixed__RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu_fixed__RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu_fixed__RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC_as_B field value |
| `hfma2_relu_fixed__RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB_as_C field value |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_b |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu_fixed__RRU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid ofmt field value |
| `hfma2_relu_fixed__RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `hfma2_relu_fixed__RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzA field value |
| `hfma2_relu_fixed__RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzB field value |
| `hfma2_relu_fixed__RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid iswzC field value |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzA cannot be .F32) |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzB cannot be .F32) |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .iswzC cannot be .F32) |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: If .ofmt is BF16_V2 then neither .FMZ nor .FTZ may be specified) |
| `hfma2_relu_fixed__RUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .ofmt cannot be .F32) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
