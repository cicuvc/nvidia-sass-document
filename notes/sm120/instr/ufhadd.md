# UFHADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFHADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1254`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath half-precision add:** `@UPg UFHADD.<F16|BF16>.<rnd>.<sat> URd,
URa.H0|H1, URc` is the F16/BF16 sibling of `UFADD`'s two-source add, with a half select on
`URa`.  It shares `UFADD`'s opcode and differs in the two input-format attributes: [81] is
fixed to 1 and [82] carries `mode16` (`DSTFMT_F16_BF16`, F16=0/BF16=1).  `extract_a` [83] is
the `EXTRACT` field (H0=0, H1=1) and sits on `URa` only; `URc` has just absolute [74] /
negate [75], and the dump does not say which of its halves is consumed.  `rnd` [79:78] (field
name `stride`, `Round1` RN=0/RM/RP/RZ), `sat` [77] (field name `ntz`), and [80] is fixed 0, so
this class has no `.FTZ` spelling.  The format-field names (`memdesc`, `stride`, `ntz`,
`nottid0`) are the packed-half GPR family's, and `SIDL_NAME` is `SIDL_NAMES@UFADD_URc` — the
encoder files it under the FP32 add's SIDL entry.

One CLASS, `IDEST_SIZE` 32: the destination is a full uniform register even though both inputs
are half-format.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only
([`index.md`](../index.md) § Blackwell-only instructions — the sm_90 uniform ALU has no FP
half).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`, in the sweep's "floating point" row with `UFADD`,
  `UFFMA`, `UFMUL`, `UFMNMX`, `UFSEL` and `UFSET`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the same note's body-size scan names the "packed-half" streams separately —
  "representative integer, multiply-high, packed-half, conversion and predicate streams obey
  `T(N) = N + 5`" — and `UFHADD`/`UFHFMA` are the only half forms in that sweep.  The GPR
  packed-half family is a different story: `HFMA2`/`HADD2` measure about 0.5 inst/clock
  ([`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Scalar family admission and
  execution pipes), which is not inherited by the uniform form.
- **RTX 5090** — the probe spelling is `UFHADD.F16 URd, UR8, UR9`: the `.F16` default, one URF
  row, and no `H0`/`H1` suffix, so the half-select field runs only at its default
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part** — the arithmetic: no rounding, `.SAT`, `BF16` or
  half-select result of `UFHADD` is checked anywhere, and the probe never reads a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: mixed-precision `F16`/`BF16` (`H0`/`H1` extract of `URa`) + `F32` `URc` → `F32` `URd`, plus `.SAT` `[0.0, 1.0]` clamping ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFHADD` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFHADD` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufhadd__UUU` | `0x1254` | `/DSTFMT_F16_BF16("F16"):mode16 /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa /EXTRACT("H0"):extract_a [-] [||] :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UFADD_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufhadd__UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | 1 |
| [82:82] | `memdesc` | 1 | `mode16` |
| [80:80] | `ftz` | 1 | *0 |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [83:83] | `nottid0` | 1 | `extract_a` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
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
| `ufhadd__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufhadd__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufhadd__UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ufhadd__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFHADD`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
