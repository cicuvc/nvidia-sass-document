# UI2FP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UI2FP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x125e`, `0x185e`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath integer→float conversion restricted to two rounding modes:** one 32-bit
uniform source (register `URb`, or a 32-bit immediate in [63:32] in the two `IR` classes) into a
32-bit uniform destination. Three CLASSes (`ui2fp__UUU`, `ui2fp__URsIR`, `ui2fp__URuIR`), and the
same `dstfmt` [77:75] / `srcfmt` [85:84]+[74] slots as `UI2F`, but `rnd` [79:78] is `RND_RN_RZ`:
only RN and RZ are legal, RM and RP have no legal encoding, and an invalid `dstfmt` or `rnd` is
an `ILLEGAL_INSTR_ENCODING_ERROR` in all three CLASSes. `IDEST_SIZE` 32, `ISRC_B_SIZE` 32,
`udp_pipe`, `INST_TYPE_COUPLED_MATH`.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `I2FP` uses the same
`rnd` slot with the same two-mode set ("Rounding mode is RN (round-to-nearest) or RZ
(round-to-zero)") and the same `srcfmt` bit positions, and treats its `P` as packing that does
not apply to a single conversion
([`../../sm90/instr/i2fp.md`](../../sm90/instr/i2fp.md) § Semantics) — so `UI2FP` reads as the
two-mode sibling of `UI2F` rather than a different conversion. The dump states no arithmetic for
either mnemonic beyond the modifier names.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — conversion row of the 46-form sweep: 256 independent operations
  in exactly 261 clocks, the common `T(N) = N + 5` one-op/clock slope after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UI2FP.F32.S32 URd, UR8`; like every other conversion form
  in that sweep it keeps the one-op/clock slope, which the note reads as "no tested internal
  function has an initiation interval above one clock"
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the RTX 5090 part** — no converted value of `UI2FP` is read back: the RN vs
  RZ rounding difference, the F16/BF16 destinations and out-of-range inputs are unverified, and
  the probe never waits for a result.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `S32 → F32` under `.RN` (`0x4f000000`) and `.RZ` (`0x4effffff`); patching missing `RM` (`1`) or `RP` (`2`) values faults `715` (`CUDA_ERROR_ILLEGAL_INSTRUCTION`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UI2FP` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UI2FP` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ui2fp__URsIR` | `0x185e` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :URd *:Sb` |
| `ui2fp__URuIR` | `0x185e` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :URd *:Sb` |
| `ui2fp__UUU` | `0x125e` | `[/dstfmt] [/srcfmt] /RND_RN_RZ("RN"):rnd :URd :URb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UI2FP_Ib`, ``SIDL_NAMES@UI2FP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ui2fp__URsIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:75] | `sz` | 3 | `dstfmt` |
| [85:84]+[74:74] | `srcfmt` | 3 | *srcfmt |
| [79:78] | `stride` | 2 | `rnd` |
| [23:16] | `Rd` | 8 | `URd` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ui2fp__URsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `ui2fp__URsIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `ui2fp__URsIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2fp__URsIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2fp__URuIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `ui2fp__URuIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `ui2fp__URuIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2fp__URuIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ui2fp__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid dstfmt field value |
| `ui2fp__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid srcfmt field value |
| `ui2fp__UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid rnd field value |
| `ui2fp__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ui2fp__UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ui2fp__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UI2FP`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
