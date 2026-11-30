# UI2I — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UI2I` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x124e`, `0x184e`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath integer→integer narrowing conversion:** `URd = truncate(URb)` from the fixed
source format S32 to a narrow destination, with saturation always on — the modifier slot is
`SATONLY` and the encoding carries no `SAT` bit. `op` [77:76] is only two bits wide and
`DSTFMT_i2i` has exactly four values (U8, S8, U16, S16), so the uniform form has no U32/S32
destination and no `_64` body; `srcfmt` is `S32ONLY`. Two CLASSes: register source
(`ui2i__URURUR_UUU`) and 32-bit immediate in [63:32] (`ui2i__URsIUR_URIR`). `IDEST_SIZE` 32,
`ISRC_B_SIZE` 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `I2I` has the same
shape — destination `insert` at [77:76], source always S32, saturation always on — and its
clamps were silicon-verified on SM120: U8 clamps to [0,255], S8 [-128,127], U16 [0,65535], S16
[-32768,32767], with no wrap
([`../../sm90/instr/i2i.md`](../../sm90/instr/i2i.md) § Verified: silicon-verified semantics
(SM120)). Those are the scalar instruction's numbers; the uniform form was never read back.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2I.S16.S32 URd, UR8`, one source in the single row
  UR8--UR11, so the timed body measures admission only (same note § Uniform RF is organized as
  20 rows of four 32-bit words); the body is at or below 256 instructions, which that note
  requires to stay away from the front-end/fetch increment
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no converted value of `UI2I` is read back: the clamp
  values, the four destination formats and out-of-range inputs are unverified for this mnemonic,
  and the probe never waits for a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.SAT` sign-extends `S8`/`S16` to 32-bit (`-200 → 0xffffff80`) and zero-extends `U8` (`300 → 0x000000ff`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UI2I` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UI2I` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ui2i__URURUR_UUU` | `0x124e` | `[/dstfmt] [/srcfmt] [/SAT] :URd :URb` |
| `ui2i__URsIUR_URIR` | `0x184e` | `[/dstfmt] [/srcfmt] [/SAT] :URd *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UI2I_Ib`, ``SIDL_NAMES@UI2I_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ui2i__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:76] | `op` | 2 | `dstfmt` |
| [23:16] | `Rd` | 8 | `URd` |
| [39:32] | `Rb` | 8 | `URb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ui2i__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2i__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2i__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2i__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2i__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UI2I`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
