# FADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x221`, `0x421`, `0x1e21`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 two-operand add:** `Rd = Ra + Rc`.  The dump declares no B operand (`ISRC_B_SIZE = 0`),
so the second source is the C slot at [39:32] — the position FFMA uses for Rb — with its
negate/absolute bits at [63]/[62] rather than [75]/[74].  Each source accepts `-` and `||`;
`RZ` reads as +0.0.  Modifiers: `ftz` [80], `rnd` [79:78] = RN/RM/RP/RZ, `sat` [77]; FADD has
FTZ only and no FMZ field, unlike FMUL/FFMA.

The dumped sm120 encoding has the register (`fadd__RRR_RR`, 0x221), Sc-immediate (`fadd__RRI_RI`,
0x421) and uniform-register (`fadd__RRU_RU`, 0x1e21) forms — 3 CLASS.  The sm_90 dump's
const-bank classes (`fadd__RRC_RC`, `fadd__RRCx_RCx`) are absent from the sm_120 dump.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `tests/asm_construct/test_fmul_fadd.py` (shared with FMUL)
  reports 268/268 cases OK against the model `fma32(a, 1.0, c)`: one rounding of `Ra + Rc`,
  RN/RM/RP/RZ per IEEE 754-2019 with ties to even ([`sm90/instr/fadd.md`](../../sm90/instr/fadd.md)
  § Verified (SM120 bit-level verification, 2026-08)).
- **RTX 5090** — zero-sum sign: exact cancellation `a == -c` gives +0, **-0 under RM**;
  `+0 + -0` gives +0 under RN/RZ/RP, -0 under RM.  `.FTZ` flushes denormal inputs and the
  denormal result sign-preserving; NaN canonicalizes to `0x7fffffff` (incl. `inf + -inf`);
  denormal + denormal is exact (`2^-149 + 2^-149 = 2^-148`), and `2^-63 + 2^-86` is `2^-63 + 1ulp`.
- **RTX 5090** — forwarding: ready at gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy
  consumers, gap 1 still reading the old destination; the static table's 5 to FXU and 4 to
  FMAI/IMAD consumers stay conservative metadata ([`fmalite_latency.md`](../fmalite_latency.md)
  § FP32 FMA-Lite operations).  FADD→FADD measures `minG=2` against a spec 4, FADD→IADD3 2
  isolated / 3 in the combined layout ([`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md)
  § GPR-domain: int_pipe / fmalighter_pipe).
- **RTX 5090** — a single-warp 1E+1O `FADD` stream runs ~1.08 clocks/instruction, an all-even
  stream ~2.81, and two same-subcore `FADD RZ` streams cost 4.30--4.42 clocks/instruction each;
  the same runs count FADD on `fmalite` with no math-pipe throttle above the idle residue
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Single-warp reuse
  discriminator / § Cross-warp half-slice discriminator).  Homogeneous FMA-Lite admission
  exposes 5 effective outstanding credits per subcore, the same window as ALU-Lite
  `FMNMX/FSEL/FSET/FSETP` ([`fixed_admission_depth.md`](../fixed_admission_depth.md)
  § Homogeneous depths).
- **Not measured on the sm_120 part**: the const-bank (`RRC`/`RRCx`) forms, which the sm_120
  dump does not carry.

## sm_90 ↔ sm_120

Present in both dumps: **5** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RRC_RC`, `RRCx_RCx`.

sm_90-only encodings: `0x1621`, `0x621`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fadd.md`](../../sm90/instr/fadd.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified (SM120 bit-level verification, 2026-08) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm90/arch/h20_compute_conflicts.md`](../../sm90/arch/h20_compute_conflicts.md) | mentions `FADD` 21× |
| architecture note | [`subcore_compute_conflict.md`](../subcore_compute_conflict.md) | mentions `FADD` 16× |
| architecture note | [`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) | mentions `FADD` 12× |
| decoder | [`tools/decode_fadd.py`](../../../tools/decode_fadd.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_fmul_fadd.py`](../../../tests/asm_construct/test_fmul_fadd.py) | exercises the instruction (presence only) |
| test / probe | [`tests/fadd_test.cu`](../../../tests/fadd_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_alulite_latency.py`](../../../tests/asm_construct/probe_alulite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_bypass_cross_throughput.py`](../../../tests/asm_construct/probe_fixed_bypass_cross_throughput.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fadd__RRI_RI` | `0x421` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra :Sc` |
| `fadd__RRR_RR` | `0x221` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :Rc` |
| `fadd__RRU_RU` | `0x1e21` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /SAT("nosat"):sat :Rd [-] [||] :Ra [-] [||] :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FADD_Imm`, ``SIDL_NAMES@FADD_Rb`, ``SIDL_NAMES@FADD_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fadd__RRI_RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [80:80] | `ftz` | 1 | `ftz` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_5(batch_t,usched_info,reuse_src_a) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `fadd__RRI_RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fadd__RRI_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fadd__RRI_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fadd__RRI_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fadd__RRR_RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fadd__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fadd__RRR_RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `fadd__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `fadd__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `fadd__RRU_RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fadd__RRU_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fadd__RRU_RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `fadd__RRU_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fadd__RRU_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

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
