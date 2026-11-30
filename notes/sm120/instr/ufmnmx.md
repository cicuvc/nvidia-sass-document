# UFMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1250`, `0x1850`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 min/max:** compares two uniform sources and writes both the selected
value to `URd` and the comparison result to a uniform predicate — `:URd … URa, URb, [!]:UPp`,
the second source replaceable by a 32-bit immediate ([63:32]).  The predicate slot is `Pp`
[89:87] with a negate bit at [90] (`[!]`); nothing in the dump says which polarity is min.  The
two `_pred` CLASSes add a *second* uniform-predicate output (`UPu`, gated by `/is_A`) ahead of
the sources.  Modifiers: `ftz` [80], `nan` [81] (nonan/NAN), `xorsign` [82]; `IDEST_SIZE` 32,
`udp_pipe` (`INST_TYPE_COUPLED_MATH`).

Blackwell-only in this repo: `UFMNMX` has no sm_90 note and is absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions).  The scalar GPR `FMNMX` is a
different instruction, but it shares this modifier vocabulary and *is* verified on sm_120
silicon — `PT` = MIN, `!PT` = MAX, default `nonan` behaves as IEEE-754-2008 minNum/maxNum,
`.NAN` propagates a canonical `0x7fffffff`, `min(+0,-0) = -0`, `max(+0,-0) = +0`, `.XORSIGN`
forces `sign(Ra) XOR sign(Rb)`, `.FTZ` flushes denormal inputs and results
([`../../sm90/instr/fmnmx.md`](../../sm90/instr/fmnmx.md) § Verified (SM120 bit-level
verification)).  None of it was repeated for the uniform form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFMNMX URd, UR8, UR9, UPT`: predicate destination
  disabled with `UPT`, both sources in the single row UR8--UR11, so the timed body measures
  admission only.  It sits in the sweep's "floating point" row next to `UFADD`, `UFMUL`,
  `UFFMA`, `UFSEL` and `UFSET`.
- **RTX 5090** — as a UDP consumer it pays the shared row service: one 128-bit URF row per clock
  per subcore, with same-subcore `IADD3`/`FFMA`/MIO UR sources delaying a three-row sensor even
  when false-predicated (same note § INT, FP, and MIO consumers meet at the same URF read service).
- **Not measured on the sm_120 part** — min/max sense selection, the predicate result, NaN and
  ±0 handling, `.XORSIGN` and the `_pred` two-predicate classes are unverified for `UFMNMX`; the
  probe never reads a result
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `UPT` = MIN, `!UPT` = MAX, default ignores NaN, `.NAN` propagates canonical `0x7fffffff`, and `.IS_A` sets `UPu = 1` iff `URa` was selected ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFMNMX` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFMNMX` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufmnmx__URURUR_UUU` | `0x1250` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :URd [-] [||] :URa [-] [||] :URb [!]:UPp` |
| `ufmnmx__URsIUR_URIR` | `0x1850` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign :URd [-] [||] :URa :Sb [!]:UPp` |
| `ufmnmx_pred__URURUR_UUU` | `0x1250` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/is_A] :URd :UPu [-] [||] :URa [-] [||] :URb [!]:UPp` |
| `ufmnmx_pred__URsIUR_URIR` | `0x1850` | `/FTZ("noftz"):ftz /NAN("nonan"):nan /XORSIGN("noxorsign"):xorsign [/is_A] :URd :UPu [-] [||] :URa :Sb [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UFMNMX_Imm`, ``SIDL_NAMES@UFMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufmnmx__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `ftz` |
| [81:81] | `input_reg_sz_32_dist` | 1 | `nan` |
| [82:82] | `memdesc` | 1 | `xorsign` |
| [65:65] | `isA` | 1 | 0 |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [62:62] | `Sb_absolute` | 1 | URb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ufmnmx__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmnmx__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmnmx__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufmnmx__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufmnmx__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmnmx__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmnmx__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufmnmx_pred__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmnmx_pred__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmnmx_pred__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufmnmx_pred__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufmnmx_pred__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufmnmx_pred__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufmnmx_pred__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFMNMX`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
