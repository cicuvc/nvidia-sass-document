# UIABS — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UIABS` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x124d`, `0x184d`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath 32-bit absolute value:** `URd = |URb|`, or `|immediate|` in
`uiabs__URsIUR_I` with the 32-bit source in [63:32]. The encoding carries no arithmetic modifier
at all — only `Rd` [23:16] and `Rb` [39:32] plus the guard and scoreboard fields — so there is
no saturation, no width select and no source negate/absolute pair. `IDEST_SIZE` 32,
`ISRC_B_SIZE` 32, `udp_pipe`, `INST_TYPE_COUPLED_MATH`; the two CLASSes' SIDL names are the
register (`UIABS_URb`) and immediate (`UIABS_Imm`) source paths.

Blackwell-only in this repo: no sm_90 note, absent from the sm_90 dump
([`../index.md`](../index.md) § Blackwell-only instructions). The scalar `IABS` documents exactly
this shape — "32-bit only", "No modifiers (no saturation, no size: strictly 32-bit)" and
`INT_MIN` wrapping to itself in two's complement
([`../../sm90/instr/iabs.md`](../../sm90/instr/iabs.md) § Semantics (verified)) — and its
uniform-register *source* form was silicon-verified on SM120 (same note § Verified: RUR form
silicon-verified (SM120)). The wrapping behaviour is the scalar instruction's; the uniform
`UIABS` itself was never read back.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one operation per clock after a five-clock
  timing boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP
  throughput).
- **RTX 5090** — the probe spelling is `UIABS URd, UR8`; the sweep keeps every destination dead,
  so no `UIABS` result reaches a consumer in the timed body
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — as a fixed UDP operation it pays the shared URF row service: one 128-bit row
  per clock per subcore, with same-subcore UR-source `IADD3`/`FFMA`/MIO conversions/`LDS [R+UR]`
  delaying a three-row sensor even when false-predicated (same note § INT, FP, and MIO consumers
  meet at the same URF read service).
- **Not measured on the RTX 5090 part** — no `UIABS` result, and no `UIABS`→`UIABS` dependency
  distance, is recorded anywhere; the only measured same-class UDP chain is `UIADD3`→`UIADD3` at
  minG 2 ([`../fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md)
  § 10. UDP/URF 固定路径).
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `abs(-42) = 42`, `abs(42) = 42`, and `abs(0x80000000) = 0x80000000` (wrapping two's complement) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UIABS` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UIABS` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uiabs__URURUR_UR` | `0x124d` | `:URd :URb` |
| `uiabs__URsIUR_I` | `0x184d` | `:URd *:Sb` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UIABS_Imm`, ``SIDL_NAMES@UIABS_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uiabs__URURUR_UR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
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
| `uiabs__URURUR_UR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiabs__URURUR_UR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uiabs__URURUR_UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiabs__URsIUR_I` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiabs__URsIUR_I` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UIABS`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
