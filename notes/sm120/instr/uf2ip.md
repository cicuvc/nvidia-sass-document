# UF2IP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UF2IP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1259`, `0x1459`, `0x1859`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed float→integer conversion:** three uniform sources — `URa`, `URb`
([71:64]) and a third operand that is either a register `URc` or a 32-bit immediate `Sc`
([63:32]) — into one 32-bit uniform destination.  Three dumped CLASSes (`RRI`, `URIUR`,
`UUU`) and no const-bank or uniform-GPR source form.  Format controls: `dstfmt` is only 2 bits
wide here (`op` [77:76]) and the dump gives `UF2IP` *no* `srcfmt` field at all — the source
format is not selectable.  Modifiers: `rnd` (`Round3` [79:78], default `ROUND`), `ntz` [74],
`relu` [75], `extract` [72] (HSEL, default `H0`).  The legality table is informative about the
destination set: `.RELU cannot be specified for unsigned destination type` is a dumped
`ILLEGAL_INSTR_ENCODING_ERROR`.  `IDEST_SIZE` 32, all three sources 32-bit, `udp_pipe`.

The `P` is packing rather than a wider datapath: the scalar sibling `F2IP` documents that its
three-register variants "support packing: merge two 8-bit values into the 32-bit destination"
([`../../sm90/instr/f2ip.md`](../../sm90/instr/f2ip.md) § Semantics), and `UF2IP` has the same
three-source shape.  The uniform form is otherwise unexplained by the dump; it has no sm_90
note and is absent from the sm_90 dump ([`../index.md`](../index.md) § Blackwell-only
instructions).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UF2IP` is in the conversion row of the 46-form sweep (256
  independent operations in exactly 261 clocks, one per clock after a five-clock boundary), and
  it is additionally one of the eight mnemonics in the integer/logic/shift/float/conversion/
  predicate mixed stream that takes the same 261 clocks — no mode-change bubble
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UF2IP.S8.F32.TRUNC URd, UR8, UR9, UR10`, the three-source
  form with everything in the UR8--UR11 row; placing the same sources in three rows drops the
  shared row service to about 0.333 inst/clock (same note § Uniform RF is organized as 20 rows
  of four 32-bit words).
- **Not measured on the sm_120 part** — no conversion or packing result of `UF2IP` has been
  checked on silicon (rounding, `.NTZ`, `.RELU`, `.EXTRACT` lane selection, saturation,
  out-of-range and NaN inputs are all unverified); the probe keeps "independent, dead UR
  destinations and never waits for their results"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: identical packing order to `UI2IP` (`URa` in `[15:8]`, `URb` in `[7:0]`, `URc.H0`/`H1` in `[31:16]`), `S8`/`U8`, `ROUND`/`TRUNC`, and `.RELU` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UF2IP` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UF2IP` 2× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `UF2IP` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uf2ip__RRI` | `0x1459` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :URd :URa :URb :Sc /EXTRACT("H0"):extract` |
| `uf2ip__URIUR` | `0x1859` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :URd :URa :Sb :URc /EXTRACT("H0"):extract` |
| `uf2ip__UUU` | `0x1259` | `[/dstfmt] [/srcfmt] /RND_ROUND_TRUNC("ROUND"):rnd /NTZ("nontz"):ntz /RELU("norelu"):relu :URd :URa :URb :URc /EXTRACT("H0"):extract` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UF2IP_Imm_URc`, ``SIDL_NAMES@UF2IP_URb_Imm`, ``SIDL_NAMES@UF2IP_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uf2ip__RRI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `dstfmt` |
| [79:78] | `stride` | 2 | `rnd` |
| [74:74] | `watch` | 1 | `ntz` |
| [75:75] | `sz` | 1 | `relu` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [71:64] | `Ra_URc` | 8 | `URb` |
| [63:32] | `Ra_offset` | 32 | `Sc` |
| [72:72] | `e` | 1 | `extract` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uf2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `uf2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `uf2ip__RRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2ip__RRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2ip__RRI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2ip__RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2ip__RRI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `uf2ip__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `uf2ip__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `uf2ip__URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2ip__URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2ip__URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2ip__URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2ip__URIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |
| `uf2ip__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `uf2ip__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `uf2ip__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uf2ip__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uf2ip__UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uf2ip__UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uf2ip__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uf2ip__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU cannot be specified for unsigned destination type) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UF2IP`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
