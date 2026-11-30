# UFSET — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFSET` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1252`, `0x1852`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 compare written to a uniform register:** `@UPg
UFSET.BF.<fcomp>[.<bop>] URd, URa, URb, [!]UPp` compares two uniform sources and writes the
boolean; its operand and modifier layout is the GPR [`FSET`](../../sm90/instr/fset.md)'s
transplanted onto uniform registers and predicates.  `fcomp` [79:76] is the 16-value FP
compare enum, `bop` [75:74] (field name `iswzA`) is AND/OR/XOR with INVALID3 illegal, `ftz` is
[80], the sources carry `-`/`||`, and the single `UPp` slot [89:87]/[90] is where `FSET`'s `Pp`
sits — the one predicate operand the Bop reads and the compare writes, so `UFSET … , UPT`
discards the predicate write.  `.BF` (BFONLY) has no bit of its own: as for
`FSET`, the dump has no `.BF`-less spelling.

Four CLASS: register/immediate × full/`_simple`, where `_simple` drops the Bop and `UPp`
altogether and the immediate replaces `URb` in `Sb` [63:32].  `IDEST_SIZE` 32, pipe `udp_pipe`,
`INST_TYPE_COUPLED_MATH`.  Blackwell-only ([`index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, the shared `T(N) = N + 5` slope, in the sweep's "floating point" row next
  to `UFADD`, `UFMUL`, `UFFMA`, `UFMNMX` and `UFSEL`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSET.EQ URd, UR8, UR9`: both sources in one row and no
  predicate read back
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — the boolean output format is measured only for the GPR form: `FSET` writes
  **1.0f (`0x3f800000`)** for TRUE and 0 for FALSE, with FCMP/Bop semantics identical to
  `FSETP` ([`sm90/instr/fset.md`](../../sm90/instr/fset.md) § Verified (SM120 bit-level
  verification)).  It was not repeated for `UFSET`.
- **Not measured on the sm_120 part** — every `UFSET`-specific result: the register polarity,
  the `fcomp`/`bop` matrix, `.FTZ`, the `Sb` form and the `_simple` alternates.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: always writes FP32 `1.0` (`0x3f800000`) / `0.0` (both `UFSET` and `UFSET.BF`), combining `cmp <bop> UPp` across `AND`/`OR`/`XOR` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFSET` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFSET` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufset__URURUR_UUU` | `0x1252` | `[/bf] [/fcomp] /FTZ("noftz"):ftz [/bop] :URd [-] [||] :URa [-] [||] :URb [!]:UPp` |
| `ufset__URsIUR_URIR` | `0x1852` | `[/bf] [/fcomp] /FTZ("noftz"):ftz [/bop] :URd [-] [||] :URa :Sb [!]:UPp` |
| `ufset_simple__URURUR_UUU` *(ALT)* | `0x1252` | `[/bf] [/fcomp] /FTZ("noftz"):ftz :URd [-] [||] :URa [-] [||] :URb` |
| `ufset_simple__URsIUR_URIR` *(ALT)* | `0x1852` | `[/bf] [/fcomp] /FTZ("noftz"):ftz :URd [-] [||] :URa :Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFSET_Imm`, ``SIDL_NAMES@UFSET_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufset__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:76] | `cmp` | 4 | `fcomp` |
| [80:80] | `ftz` | 1 | `ftz` |
| [75:74] | `iswzA` | 2 | `bop` |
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
| `ufset__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `ufset__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufset__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufset__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufset__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufset__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `ufset__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufset__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufset__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufset_simple__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufset_simple__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufset_simple__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufset_simple__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufset_simple__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufset_simple__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufset_simple__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFSET`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
