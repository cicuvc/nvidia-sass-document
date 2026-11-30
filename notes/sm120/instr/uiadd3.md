# UIADD3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UIADD3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1290`, `0x1890`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform three-input integer add:** `URd = URa + URb + URc (mod 2^32)`, with `[-]` negating
an individual source.  `UPu` captures the carry of the first stage `(URa + URb) >= 2^32` and
`UPv` the carry of the second stage `((URa + URb) mod 2^32) + URc >= 2^32`.  The `.X` overlay
adds explicit carry-ins instead: `sum += UPp + UPq`, each set predicate contributing 1, with
`[!]` negating the input bit and `[~]` (not `[-]`) inverting a source.  Negating both `URa` and
`URb` is an illegal encoding — the dump rejects it as "nA-URb"/"URa-nB", and the `.X` invert
pair as "invA-URb"/"Ra-invB".

Four CLASSes, all 32-bit, over `0x1290` (register middle source) and `0x1890` (immediate
middle source), each with and without `.X`.  There is no constant-bank operand class on the
uniform path, and the 64-bit width is the separate `UIADD3.64`, not a suffix of these classes.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — 16 cases pass, including three-input overflow
  (`0xFFFFFFFF*3` produces carries 1 and 1), negated sources, the immediate form and the `.X`
  carry chain ([`sm90/instr/uiadd3.md`](../../sm90/instr/uiadd3.md) § Pu and Pv,
  [`test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py)).
- **RTX 5090 (GB202)** — pipe level: `UIADD3` and `UIADD3.X` are in the integer/address row of
  the 46-form sweep, at 261 clocks for 256 independent operations, and `UIADD3` measures
  0.975 inst/clock in the single-warp throughput table
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202)** — `UIADD3` is also the phase-aligned write-visibility probe that bound
  fixed UDP commit at two independently addressed 32-bit write services per clock
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uiadd3.md`](../../sm90/instr/uiadd3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Empirical confirmation (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) | mentions `UIADD3` 14× |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `UIADD3` 6× |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UIADD3` 5× |
| test / probe | [`tests/asm_construct/test_uiadd3.py`](../../../tests/asm_construct/test_uiadd3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hmma_indexed_rf.py`](../../../tests/asm_construct/probe_hmma_indexed_rf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mov_indexed_rf.py`](../../../tests/asm_construct/probe_mov_indexed_rf.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uiadd3__URURUR_URURUR` | `0x1290` | `:URd :UPu :UPv [-] :URa [-] :URb [-] :URc` |
| `uiadd3__URsIUR_RIR` | `0x1890` | `:URd :UPu :UPv [-] :URa *:Sb [-] :URc` |
| `uiadd3_x__URURUR_URURUR` | `0x1290` | `[/X] :URd :UPu :UPv [~] :URa [~] :URb [~] :URc [!]:UPp [!]:UPq` |
| `uiadd3_x__URsIUR_RIR` | `0x1890` | `[/X] :URd :UPu :UPv [~] :URa *:Sb [~] :URc [!]:UPp [!]:UPq` |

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
| `SIDL_NAME` | ``SIDL_NAMES@UIADD3_Ib`, ``SIDL_NAMES@UIADD3_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uiadd3__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [31:24] | `Ra` | 8 | `URa` |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [75:75] | `sz` | 1 | URc@negate |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [79:77] | `Pq` | 3 | * 7 |
| [80:80] | `ftz` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uiadd3__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uiadd3__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `uiadd3__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: URa-nB) |
| `uiadd3__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3__URsIUR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uiadd3_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uiadd3_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `uiadd3_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `uiadd3_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uiadd3_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uiadd3_x__URsIUR_RIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uiadd3_x__URsIUR_RIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
