# UFHFMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFHFMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1255`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath half-precision fused multiply-add:** `@UPg
UFHFMA.<F16|BF16>.<rnd>.<sat> URd, URa.H0|H1, URb.H0|H1, URc` is the F16/BF16 sibling of
`UFFMA`'s three-source FMA.  It shares `UFFMA`'s opcode; [81] is fixed to 1 and [82] carries
`mode16` (`DSTFMT_F16_BF16`, F16=0/BF16=1).  Unlike `UFHADD` it selects a half on *both*
multiplicand sources: `extract_a` [83] and `extract_b` [84] (the dump's `nottid0`/`clear`
slots, `EXTRACT` H0=0/H1=1); the addend `URc` has only absolute [74] / negate [75].  `rnd`
[79:78] (field name `stride`, RN=0/RM/RP/RZ), `sat` [77] (field name `ntz`), and `fmz`
[80],[76] is fixed 0 — so this class has no `.FTZ`/`.FMZ` spelling, whereas `fmz` is a real
field on `UFFMA`.  `SIDL_NAME` is `SIDL_NAMES@UFFMA_URb_URc`.

One CLASS, all three sources uniform registers (no immediate form), `IDEST_SIZE` 32, pipe
`udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only ([`index.md`](../index.md) §
Blackwell-only instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — it is also one of the eight mnemonics in the instruction-by-instruction mixed
  stream (`UIADD3`, `UIMAD.HI`, `USHF`, `UFFMA`, `UFHFMA`, `UF2IP`, `UISETP`, `UPLOP3`) that
  takes the same 261 clocks for 256 instructions; the note concludes that "switching among
  integer, float, conversion and predicate functions introduces no observable mode-change
  bubble" (same section).
- **RTX 5090** — the probe spelling is `UFHFMA.F16 URd, UR8, UR9, UR10`: `.F16`, all three
  sources in one URF row, and no `H0`/`H1` suffixes, so both half-select fields run at their
  default ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part** — the arithmetic: single rounding, `.SAT`, `BF16` and the
  two half selects are unverified for `UFHFMA`, and no result is ever read.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` `URa * URb + F32 URc → F32 URd` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFHFMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFHFMA` 2× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufhfma__UUU` | `0x1255` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa /EXTRACT("H0"):extract_a [-] [||] :URb /EXTRACT("H0"):extract_b [-] [||] :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UFFMA_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufhfma__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | 1 |
| [82:82] | `memdesc` | 1 | `mode16` |
| [80:80]+[76:76] | `fmz` | 2 | *0 |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [83:83] | `nottid0` | 1 | `extract_a` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [84:84] | `clear` | 1 | `extract_b` |
| [62:62] | `Sb_absolute` | 1 | URb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [74:74] | `watch` | 1 | URc@absolute |
| [75:75] | `sz` | 1 | URc@negate |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ufhfma__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufhfma__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufhfma__UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufhfma__UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ufhfma__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFHFMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
