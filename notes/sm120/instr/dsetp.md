# DSETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DSETP` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x22a`, `0x42a`, `0x1e2a`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**FP64 compare-set-predicate:** `Pu, Pv = Ra <test> Rc`, combined with the accumulator `Pp`
through `.bop` — the FP64 member of the FSETP (F32) / HSET2 (F16) family.  There is no GPR
result: `IDEST_SIZE = 0` (this note's *Properties* table).

- `.test` is the 4-bit `DSETP_FCMP` enum at [79:76]: `MIN`, `LT`, `EQ`, `LE`, `GT`, `NE`,
  `GE`, `NUM`, `NAN`, `LTU`, `EQU`, `LEU`, `GTU`, `NEU`, `GEU`, `MAX` (0…15).
  - The 14 standard modes (`LT`–`GE`, `NUM`, `NAN`, `LTU`–`GEU`) match `FSETP` exactly:
    `Pu = cmp <bop> ([!]Pp)` and `Pv = (!cmp) <bop> ([!]Pp)` (ordered modes false on NaN,
    unordered modes true on NaN, `-0.0 == +0.0`).
  - **`MIN` (0) and `MAX` (15) are NOT constant `F`/`T` — they are IEEE-754 minNum/maxNum
    select helpers** (used to lower FP64 `fmin`/`fmax` with `SEL`): `Pu = 1` iff `Ra` should
    be selected (`MIN`: `Ra <= Rc` or `Rc` is NaN while `Ra` is not; `MAX`: `Ra > Rc` or `Rc`
    is NaN while `Ra` is not), and **`Pv = 1` iff both `Ra` and `Rc` are NaN** (otherwise `0`).
- `.bop` at [75:74]: `AND` (default), `OR`, `XOR`; value 3 is invalid.
- `Pu` at [83:81], `Pv` at [86:84], `Pp` at [89:87] with negation at [90]; `Pp = PT` starts a
  chain.  `Ra` takes `-`/`||` ([72]/[73]), `Rc` takes `-`/`||` ([63]/[62])
  ([`sm90/instr/dsetp.md`](../../sm90/instr/dsetp.md) § Modifiers).

The dumped sm_120 encoding has **6 CLASS**: the 5-field form `RRR` 0x22a / `RRsI` 0x42a /
`RRU` 0x1e2a, plus three `dsetp_simple` ALT classes over the same opcodes that write `Pu` only
and carry no `Pv`/`Pp` (`/test :Pu [-] [||] :Ra [-] [||] :Rc`).  The sm_90 `RRC`/`RRCx`
const-bank forms are absent.  The instruction is retyped `INST_TYPE_DECOUPLED_RD_WR_SCBD` /
`$VQ_FP64` on sm_120.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 16 `DSETP_FCMP` modes (`MIN`–`MAX`, including ordered vs
  unordered NaN handling, `-0.0 == +0.0`, and the `MIN`/`MAX` minNum/maxNum `Pu`/`Pv` semantics
  above), all 3 `.bop` ops (`AND`/`OR`/`XOR`) × `PT`/`!PT`, and `dsetp_simple` are
  silicon-verified ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).
- **RTX 5090 (GB202, sm_120)** — DSETP is named as a member of the redirectable FP64 admission
  path (`DADD/DMUL/DFMA/DSETP/CLMAD`, one SM-shared backend, result protected by a scoreboard),
  and it increments the `fp64` NCU counter by exactly +128 on its own
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Conclusion,
  [`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **Not measured on the sm_120 part** — DSETP-specific redirect timing or predicate-visibility
  distance (the isolated redirect table probes only `DADD`/`DMUL`/`DFMA`/`CLMAD.LO`).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RRC_RC`, `RRCx_RCx`.

sm_90-only encodings: `0x162a`, `0x62a`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/dsetp.md`](../../sm90/instr/dsetp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`sm100/instr/dsetp.md`](../../sm100/instr/dsetp.md) | mentions `DSETP` 2× |
| architecture note | [`sm103/instr/dsetp.md`](../../sm103/instr/dsetp.md) | mentions `DSETP` 2× |
| architecture note | [`sm107/instr/dsetp.md`](../../sm107/instr/dsetp.md) | mentions `DSETP` 2× |
| decoder | [`tools/decode_dsetp.py`](../../../tools/decode_dsetp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_subcore_compute_conflict.py`](../../../tests/asm_construct/probe_subcore_compute_conflict.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `dsetp__RRR_RR` | `0x22a` | `[/test] [/bop] :Pu :Pv [-] [||] :Ra [-] [||] :Rc [!]:Pp` |
| `dsetp__RRU_RU` | `0x1e2a` | `[/test] [/bop] :Pu :Pv [-] [||] :Ra [-] [||] :URc [!]:Pp` |
| `dsetp__RRsI_RI` | `0x42a` | `[/test] [/bop] :Pu :Pv [-] [||] :Ra :Sc [!]:Pp` |
| `dsetp_simple__RRR_RR` *(ALT)* | `0x22a` | `[/test] :Pu [-] [||] :Ra [-] [||] :Rc` |
| `dsetp_simple__RRU_RU` *(ALT)* | `0x1e2a` | `[/test] :Pu [-] [||] :Ra [-] [||] :URc` |
| `dsetp_simple__RRsI_RI` *(ALT)* | `0x42a` | `[/test] :Pu [-] [||] :Ra :Sc` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_C_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@DSETP_Imm`, ``SIDL_NAMES@DSETP_Rc`, ``SIDL_NAMES@DSETP_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FP64` |

## Encoding

Bit map of the first layout (`dsetp__RRR_RR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:76] | `cmp` | 4 | `test` |
| [75:74] | `iswzA` | 2 | `bop` |
| [83:81] | `Pu` | 3 | `Pu` |
| [86:84] | `cop` | 3 | `Pv` |
| [31:24] | `Ra` | 8 | `Ra` |
| [73:73] | `sz` | 1 | Ra@absolute |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rc` |
| [62:62] | `Sb_absolute` | 1 | Rc@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rc@negate |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `dsetp__RRR_RR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `dsetp__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp__RRR_RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dsetp__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dsetp__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dsetp__RRU_RU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `dsetp__RRU_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp__RRU_RU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp__RRU_RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `dsetp__RRU_RU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `dsetp__RRU_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dsetp__RRsI_RI` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `dsetp__RRsI_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp__RRsI_RI` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp__RRsI_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dsetp_simple__RRR_RR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp_simple__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp_simple__RRR_RR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `dsetp_simple__RRR_RR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `dsetp_simple__RRR_RR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dsetp_simple__RRU_RU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp_simple__RRU_RU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp_simple__RRU_RU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `dsetp_simple__RRU_RU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `dsetp_simple__RRU_RU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `dsetp_simple__RRsI_RI` | `OOR_REG_ERROR` | Register Ra is out of range |
| `dsetp_simple__RRsI_RI` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `dsetp_simple__RRsI_RI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fma64lite_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
