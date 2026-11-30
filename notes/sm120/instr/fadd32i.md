# FADD32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FADD32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x421`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 add with a self-encoded 32-bit immediate:** `Rd = Ra + Sc`, `Sc` a raw FP32 pattern in
[63:32].  `Ra` keeps its `-`/`||` modifiers and `RZ` reads as +0.0; the immediate is the only
second source — the class has no register, uniform-register or const-bank sibling.

The mined class (`fadd32i_`, ALT, opcode 0x421) carries `ftz` [80] and nothing else: `rnd`
[79:78] and `sat` [77] are hard-wired to 0 (`stride`/`ntz` = `*0`), so there is no
rounding-mode or saturation spelling on this mnemonic — unlike `fadd__RRI_RI`, which exposes
`/Round1` and `/SAT` over the same immediate field.  The sm_90 dump has the same single class
with the same fixed fields, so the sm_120 shape is unchanged; FADD32I remains a distinct
mnemonic over the FADD encoding 0x421.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FADD32I` is one of the six dynamically measured FP32
  FMA-Lite producers (`FADD FADD32I FFMA FFMA32I FMUL FMUL32I`) and has *exactly* the same
  matrix as FADD: ready at gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy, with gap 1
  reading the old destination ([`fmalite_latency.md`](../fmalite_latency.md) § Scope /
  § FP32 FMA-Lite operations).  The probe body is `FADD32I R40, R24, 0f3f000000` in
  [`probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py).
- **RTX 5090** — no add/multiply/fused/immediate difference is visible at the result-ready
  boundary: "No distinction is visible between add, multiply, fused multiply-add, and
  immediate forms at the result-ready boundary", so the immediate form inherits FADD's bypass
  point rather than a later one.
- **RTX 5090 (pipe level, applies here)** — the FP32 FMA-Lite body accepts approximately one
  instruction per clock when source reuse leaves at most one operand in each parity bank, and
  its homogeneous admission exposes 5 effective outstanding credits per subcore (measured
  with `FFMA`, `FADD`, `FMUL` as representatives)
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § FP32 lighter pipe;
  [`fixed_admission_depth.md`](../fixed_admission_depth.md) § Homogeneous depths).
- **RTX 5090** — a predicated-off packed-FP16 stream and every tested fmalighter stream
  (FADD, FFMA, IMAD) mutually serialize near four clocks, an early steering/mode constraint
  in front of execution, so an FP16 stream co-resident with `FADD32I` costs more than the
  pure RF-collection model predicts
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Refined family sharing).
- **Not measured**: no arithmetic bit-level test targets the `_32I` spelling — the 268/268
  FADD rounding verification runs the register form — and the sm_90 note records the
  `FADD32I`↔`FADD` relationship as not explored
  ([`sm90/instr/fadd.md`](../../sm90/instr/fadd.md) § Open questions).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `FADD32I R11, R8, 0f3fc00000` (`2.5 + 1.5 = 4.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/fadd32i.md`](../../sm90/instr/fadd32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm100/instr/fadd32i.md`](../../sm100/instr/fadd32i.md) | mentions `FADD32I` 2× |
| architecture note | [`sm103/instr/fadd32i.md`](../../sm103/instr/fadd32i.md) | mentions `FADD32I` 2× |
| architecture note | [`sm107/instr/fadd32i.md`](../../sm107/instr/fadd32i.md) | mentions `FADD32I` 2× |
| test / probe | [`tests/asm_construct/probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `fadd32i_` *(ALT)* | `0x421` | `/FTZ("noftz"):ftz :Rd [-] [||] :Ra :Sc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FADD_Imm` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`fadd32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [80:80] | `ftz` | 1 | `ftz` |
| [79:78] | `stride` | 2 | *0 |
| [77:77] | `ntz` | 1 | *0 |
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
| `fadd32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `fadd32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `fadd32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a |
| `fadd32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `FADD32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/fadd32i.md`](../../sm90/instr/fadd32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
