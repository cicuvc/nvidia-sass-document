# FFMA32I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`FFMA32I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fmalighter_pipe`; opcode(s) `0x823`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP32 fused multiply-add with a 32-bit immediate multiplicand:** `Rd = Ra * Sb + Rc`, where
`Sb` is a binary32 literal carried in bits [63:32] and the addend `Rc` sits in [71:64]; the
product and the addend share one rounding.  It is `FFMA`'s fused operation with the B operand
read from the instruction word instead of a register: the sm_120 dump keeps both spellings on
one opcode — `0x823` is listed both for `FFMA`'s `RIR` CLASS (`Register × F32Imm × Register`)
and for `FFMA32I` ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Variant overview) — and
the two encodings differ only in that `FFMA32I` pins the rounding field.

`Ra` and `Rc` accept negate `-` and absolute `||`; the immediate accepts neither.  `sat`
[77] and the two-bit `fmz` field [80],[76] are spellable, but `rnd` [79:78] is fixed to 0 in
the dumped CLASS, so `FFMA32I` is RN-only — none of `FFMA`'s `.RM`/`.RP`/`.RZ` forms exist.
`.reuse` bits exist for `Ra` and `Rc` only, since the immediate costs no register read.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `FFMA32I` is in the measured FMA-Lite producer set, written
  with the immediate as a hex float: `FFMA32I R40, R24, 0f3f000000, R28`.  It measures the
  same matrix as `FADD`/`FFMA` — gap 2 to ALU Lite, ALU Heavy, FMA Lite and FMA Heavy, gap 1
  still reading the old destination — and the note records no distinction between add,
  multiply, fused multiply-add and immediate forms at the result-ready boundary
  ([`fmalite_latency.md`](../fmalite_latency.md) § FP32 FMA-Lite operations).
- **RTX 5090** — leaf counter: +128 FMA Lite per 128-instruction stream
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FMA Lite), the same leaf
  as the register `FFMA`.
- **Not measured**: no bit-exact arithmetic test runs `FFMA32I` (no rounding, saturation,
  denormal or NaN vectors), so its fused-rounding behaviour is inherited from the `FFMA`
  bit-level work rather than re-measured
  ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Verified (SM120 bit-level
  verification)).  The one measured `FFMA` immediate-throughput variant is the C-side
  immediate spelling, not this B-side form
  ([`test_ffma_throughput.py`](../../../tests/asm_construct/test_ffma_throughput.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `FFMA32I R11, R8, 0f40000000, R10` (`3.0 * 2.0 + 1.5 = 7.5`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ffma32i.md`](../../sm90/instr/ffma32i.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`fmalite_latency.md`](../fmalite_latency.md) | FMA-Lite latency matrix (universal t+2 FP32 bypass) |
| architecture note | [`sm100/instr/ffma32i.md`](../../sm100/instr/ffma32i.md) | mentions `FFMA32I` 2× |
| architecture note | [`sm103/instr/ffma32i.md`](../../sm103/instr/ffma32i.md) | mentions `FFMA32I` 2× |
| architecture note | [`sm107/instr/ffma32i.md`](../../sm107/instr/ffma32i.md) | mentions `FFMA32I` 2× |
| test / probe | [`tests/asm_construct/probe_fmalite_latency.py`](../../../tests/asm_construct/probe_fmalite_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_raw_vector_recheck.py`](../../../tests/asm_construct/probe_scalar_raw_vector_recheck.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ffma32i_` *(ALT)* | `0x823` | `/FMZ_hfma2("nofmz_hfma2"):fmz /SAT("nosat"):sat :Rd [-] [||] :Ra :Sb [-] [||] :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `ILABEL_Rc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@FFMA_Imm_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ffma32i_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [80:80]+[76:76] | `fmz` | 2 | `fmz` |
| [79:78] | `stride` | 2 | *0 |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [74:74] | `watch` | 1 | Rc@absolute |
| [75:75] | `sz` | 1 | Rc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_4(batch_t,usched_info,reuse_src_a,reuse_src_c) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ffma32i_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmz field value |
| `ffma32i_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ffma32i_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `ffma32i_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `ffma32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_a, reuse_src_c |
| `ffma32i_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |

## Pipe and latency

Compute pipe(s): `fmalighter_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `FFMA32I` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/ffma32i.md`](../../sm90/instr/ffma32i.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
