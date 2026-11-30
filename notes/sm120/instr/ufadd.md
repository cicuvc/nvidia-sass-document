# UFADD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UFADD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1254`, `0x1454`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 add:** `URd = URa + URc`.  Both sources are uniform registers, or
`URa` plus a 32-bit self-encoded immediate in [63:32]; the dumped attribute list gives the
`-`/`||` pair to each source (source A at [72]/[73], source C at [75]/[74]) and no modifier
to the destination.  Modifier fields: `ftz` [80] (noftz/FTZ), `rnd` [79:78] (`Round1`,
default RN), `sat` [77] (nosat).  `IDEST_SIZE` is 32, the only destination is a uniform
register, and the only pipe is `udp_pipe` (`INST_TYPE_COUPLED_MATH`).

`UFADD` has no sm_90 note and is absent from the sm_90 dump — the sm_90 uniform ALU has no
FP half ([`../index.md`](../index.md) § Blackwell-only instructions).  The half-precision
sibling `UFHADD` reuses the same opcode and differs in the attributes that carry the input
format ([81] = 1 plus [82] = `mode16` in the dumped `ufhadd__UUU` class), so the FP32 and
the F16/BF16 add are separate mnemonics over one opcode rather than two encodings apart.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `UFADD` is one of the 46 coupled-UDP forms for which 256
  independent operations take exactly 261 clocks, i.e. `T(N) = N + 5`: one operation per
  clock after a five-clock timing boundary, with no slower initiation interval
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — with `yield=0` a single warp reaches 0.975 inst/clock on `UFADD` (listed
  together with `UFFMA`, `UFMUL`, `UIMNMX`); the shortfall is that same timing boundary, and
  the note explicitly attributes the half-rate lone-warp figure seen with `yield=1` to
  scheduler yield, not to the UDP pipe.
- **RTX 5090** — the probe spelling is `UFADD URd, UR8, UR9` with every source in the single
  row UR8--UR11, so the timed body isolates the add from operand collection; the read side
  spends one 128-bit URF row per clock per subcore, so distinct-row source placement, not the
  number of operands, is what costs throughput (same note § Uniform RF is organized as 20
  rows of four 32-bit words).
- **Not measured on the sm_120 part** — the arithmetic.  The probe uses "independent, dead
  UR destinations and never waits for their results"
  ([`probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py)), so no rounding, NaN,
  denormal or `.SAT` result of `UFADD` is verified on silicon and no dependent UFADD→UFADD
  latency is recorded anywhere in the repo.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `RN`/`RM`/`RP`/`RZ` rounding (`1.0 + 2^-24 → 0x3f800001` on `RP`), `.SAT` unit-interval `[0.0, 1.0]` clamping (`NaN → 0.0`, `-0.5 → 0.0`, `0.25 + 0.5 → 0.75`, `1.5 → 1.0`), and `.FTZ` subnormal flushing ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`UFADD` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFADD` 3× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `UFADD` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufadd__URURUR_UUU` | `0x1254` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa [-] [||] :URc` |
| `ufadd__URURsI_URURI` | `0x1454` | `/FTZ("noftz"):ftz /Round1("RN"):rnd /SAT("nosat"):sat :URd [-] [||] :URa :Sc` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UFADD_Imm`, ``SIDL_NAMES@UFADD_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufadd__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [81:81] | `input_reg_sz_32_dist` | 1 | 0 |
| [80:80] | `ftz` | 1 | `ftz` |
| [79:78] | `stride` | 2 | `rnd` |
| [77:77] | `ntz` | 1 | `sat` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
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
| `ufadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufadd__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ufadd__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufadd__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ufadd__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufadd__URURsI_URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFADD`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
