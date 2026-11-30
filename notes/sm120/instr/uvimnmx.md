# UVIMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UVIMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x124a`, `0x184a`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath packed min/max:** `URd = min|max(URa, URb|Sb)` with a uniform predicate input
`UPp` ([89:87], negate at [90]) selecting the sense — `UPp = 1` (`UPT`) = **MIN**, `UPp = 0`
(`!UPT`) = **MAX** — matching scalar `VIMNMX` and `UIMNMX`. Unlike `UIMNMX`, there is no
predicate output and no force-select input. `fmt` (slot `pmode`, [74:72]) is `FMT_vimnmx`:
`U32`, `S32`, `U16x2`, `S16x2`, `U8x4`, `S8x4` — each lane is compared independently in its own
signedness and width. `relu` is bit [76] (allowed on signed formats only) and clamps each negative
result lane to `0` (`max(min|max(a_i, b_i), 0)`). Two CLASSes: three-register (`0x124a`), and
`URa` with a 32-bit immediate in [63:32] (`0x184a`). `IDEST_SIZE` 32, `ISRC_A_SIZE`/`ISRC_B_SIZE`
32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

`UVIMNMX` is the uniform mnemonic ptxas emits in descriptor range-policy lowering:
`UVIMNMX.S32 UR10, UR4, 0xc` (with `!UPT` hidden), i.e. `UR10 = max(UR4, 12)`
([`../../sm90/instr/ldg.md`](../../sm90/instr/ldg.md) § Semantics).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock
  timing boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090** — the probe spelling is `UVIMNMX.U8x4 URd, UR8, UR9, UPT`, the packed 4×8 form
  with both sources in the single row UR8--UR11 and the predicate destination disabled
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090 (GB202, sm_120)** — functional verification across all 6 legal formats
  (`U32`/`S32`/`U16x2`/`S16x2`/`U8x4`/`S8x4`), both `UPT` (MIN) and `!UPT` (MAX) polarities,
  `.RELU` per-lane clamping to `0` on signed formats, and the 32-bit immediate form matches the
  per-lane model above bit-for-bit
  ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **Not measured on the RTX 5090 part** — `UVIMNMX` dependency distance (the only measured
  same-class UDP chain is `UIADD3`→`UIADD3` at minG 2,
  [`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).

## sm_90 ↔ sm_120

`UVIMNMX` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UVIMNMX` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uvimnmx__URIR_URsIUR` | `0x184a` | `[/fmt] /RELU("norelu"):relu :URd :URa *:Sb [!]:UPp` |
| `uvimnmx__UUU_URURUR` | `0x124a` | `[/fmt] /RELU("norelu"):relu :URd :URa :URb [!]:UPp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UVIMNMX_Ib`, ``SIDL_NAMES@UVIMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uvimnmx__URIR_URsIUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:72] | `pmode` | 3 | `fmt` |
| [76:76] | `memdesc` | 1 | `relu` |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | *7 |
| [86:84] | `cop` | 3 | *7 |
| [31:24] | `Ra` | 8 | `URa` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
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
| `uvimnmx__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `uvimnmx__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uvimnmx__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uvimnmx__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uvimnmx__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU may only be specified if .fmt is a signed data type) |
| `uvimnmx__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid fmt field value |
| `uvimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uvimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uvimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uvimnmx__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uvimnmx__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .RELU may only be specified if .fmt is a signed data type) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UVIMNMX`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
