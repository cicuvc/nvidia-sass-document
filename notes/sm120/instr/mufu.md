# MUFU — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`MUFU` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x308`, `0x908`, `0x1d08`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Single-operand transcendental / special-function unit on `mio_pipe` (`VIRTUAL_QUEUE=$VQ_MUFU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD`): `Rd = Op([-][||]Rb)` with `ISRC_A_SIZE = 0`.

- **FP32 ops (`MUFU_OP`):** `COS(2π·x)`, `SIN(2π·x)` (**argument in turns, not radians**), `EX2` (`2^x`), `LG2` (`log2(x)`), `RCP` (`1/x`), `RSQ` (`1/√x`), `SQRT` (`√x`), `TANH` (`tanh(x)`), plus double-precision high-32-bit seeds `RCP64H` and `RSQ64H`.
- **Scalar 16-bit ops (`mufu_fp16__*`):** `COS`, `SIN`, `EX2`, `LG2`, `RCP`, `RSQ`, `SQRT`, `TANH` in `.F16` or `.BF16`, reading `Rb.H0` (bits `[15:0]`) and writing `Rd[15:0]` with upper 16 bits zeroed.
- On `sm_120`, constant-bank operand forms (`RC`, `RCx`, opcodes `0xb08`, `0x1b08`) are removed relative to `sm_90`, leaving `RR`, `RI`, and `RU` (`0x308`, `0x908`, `0x1d08`).

## Measured behaviour

- **FP32 accuracy & turn convention (RTX 5090, GB202, sm_120):** swept across thousands of normal FP32 inputs plus specials ([`tests/asm_construct/test_mufu.py`](../../../tests/asm_construct/test_mufu.py)): `RCP`, `RSQ`, `SQRT` are correctly rounded (≤ 1–2 ULP, max rel err `1.1e-7`–`1.3e-7`); `EX2` max `2.7e-6`, `LG2` max `3.6e-6`, `TANH` max `9.5e-6` (and `TANH` passes denormals through bit-exact); `COS`/`SIN` take **turns** (`COS(0.5) = -1`, `SIN(0.25) = 1`, abs err ≤ `3.6e-7` up to `|x| = 32` turns).  ([`sm90/instr/mufu.md`](../../sm90/instr/mufu.md).)
- **Latency & throughput (RTX 5090, GB202, sm_120):** dependent scoreboard chain measures **18.02 cycles** (±0.02) uniformly across all 10 ops ([`tests/asm_construct/test_mufu_latency.py`](../../../tests/asm_construct/test_mufu_latency.py)); independent throughput adds **+2.01 cycles/op** over the 6.18-cycle single-warp issue baseline (~1 op per 2 cycles SFU rate; [`tests/asm_construct/test_mufu_throughput.py`](../../../tests/asm_construct/test_mufu_throughput.py)).  ([`sm90/instr/mufu.md`](../../sm90/instr/mufu.md), [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md).)
- **Native F16/BF16 & 64H seeds (RTX 5090, GB202, sm_120):** `MUFU.{SQRT,EX2,LG2}.F16` and `MUFU.{RCP,SQRT}.BF16` execute natively (`SQRT.F16(4.0) → 2.0`, `EX2.F16(4.0) → 16.0`, `LG2.F16(4.0) → 2.0`, `RCP.BF16(4.0) → 0.25`, `SQRT.BF16(4.0) → 2.0`, upper 16 bits zeroed); `MUFU.RCP64H(0x40000000) → 0x3fdf7a38` and `MUFU.RSQ64H(0x40100000) → 0x3fe67120`.  ([`sm90/instr/mufu.md`](../../sm90/instr/mufu.md), [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py).)

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **8** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RC`, `RCR_RC`, `RCx`, `RCxR_RCx`.

sm_90-only encodings: `0x1b08`, `0xb08`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/mufu.md`](../../sm90/instr/mufu.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (cuobjdump, sm_90), § Verified: semantics + quantitative error (SM120, clean hand-built ELF, 2026-08), § Exact semantics — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `2026-08` |
| architecture note | [`mio_lsu_xu_topology.md`](../mio_lsu_xu_topology.md) | mentions `MUFU` 50× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `MUFU` 17× |
| architecture note | [`sm90/arch/h800_mio_queue_topology.md`](../../sm90/arch/h800_mio_queue_topology.md) | mentions `MUFU` 9× |
| decoder | [`tools/decode_mufu.py`](../../../tools/decode_mufu.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_mio2rf_mufu_forward.py`](../../../tests/asm_construct/probe_mio2rf_mufu_forward.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mufu_forward_under_rf_block.py`](../../../tests/asm_construct/probe_mufu_forward_under_rf_block.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mufu_lsu_collect_timing.py`](../../../tests/asm_construct/probe_mufu_lsu_collect_timing.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_mufu_lsu_forward.py`](../../../tests/asm_construct/probe_mufu_lsu_forward.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `mufu__RIR_RI` | `0x908` | `[/mufuop] :Rd :Sb` |
| `mufu__RRR_RR` | `0x308` | `[/mufuop] :Rd [-] [||] :Rb` |
| `mufu__RUR_RU` | `0x1d08` | `[/mufuop] :Rd [-] [||] :URb` |
| `mufu_fp16__RI` | `0x908` | `[/mufuop] [/fmt] :Rd :Sb` |
| `mufu_fp16__RR` | `0x308` | `[/mufuop] [/fmt] :Rd [-] [||] :Rb /HSEL("H0"):extract` |
| `mufu_fp16__RU` | `0x1d08` | `[/mufuop] [/fmt] :Rd [-] [||] :URb /HSEL("H0"):extract` |
| `mufu_fp16_swap__RR` *(ALT)* | `0x308` | `[/mufuop] [/fmt] :Rd [-] [||] :Rb /HSEL("H0"):extract` |
| `mufu_fp16_swap__RU` *(ALT)* | `0x1d08` | `[/mufuop] [/fmt] :Rd [-] [||] :URb /HSEL("H0"):extract` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_B_SIZE` | `16`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@MUFU_Imm`, ``SIDL_NAMES@MUFU_Rb`, ``SIDL_NAMES@MUFU_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_MUFU` |

## Encoding

Bit map of the first layout (`mufu__RIR_RI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:74] | `mufuop` | 4 | `mufuop` |
| [73:72] | `memType` | 2 | 0 |
| [23:16] | `Rd` | 8 | `Rd` |
| [63:32] | `Ra_offset` | 32 | Sb convertFloatType(mufuop == `MUFU_OP@RCP64H || mufuop == `MUFU_OP@RSQ64H, F64Imm, F32Imm) |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `mufu__RIR_RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu__RIR_RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu__RIR_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu__RRR_RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu__RRR_RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu__RRR_RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mufu__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu__RUR_RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu__RUR_RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu__RUR_RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mufu__RUR_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu_fp16__RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu_fp16__RI` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu_fp16__RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu_fp16__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu_fp16__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu_fp16__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mufu_fp16__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid extract field value |
| `mufu_fp16__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu_fp16__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu_fp16__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu_fp16__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mufu_fp16__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid extract field value |
| `mufu_fp16__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu_fp16_swap__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu_fp16_swap__RR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu_fp16_swap__RR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `mufu_fp16_swap__RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid extract field value |
| `mufu_fp16_swap__RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `mufu_fp16_swap__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mufuop field value |
| `mufu_fp16_swap__RU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `mufu_fp16_swap__RU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `mufu_fp16_swap__RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid extract field value |
| `mufu_fp16_swap__RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
