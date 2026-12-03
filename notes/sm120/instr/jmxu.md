# JMXU — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`JMXU` — `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, compute pipe(s) `cbu_pipe`; opcode(s) `0x1959`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Absolute uniform-register indirect jump on `cbu_pipe` (`jmxu_` / `jmxu_rel_`, opcode `0x1959`, `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, identical encoding on `sm_90` and `sm_120`): `@Pg JMXU{.INC/.DEC}{.U/.DIV/.CONV} [!]Pp, {URa,URa+1}, off`.

- **Runtime target formula:** `target = {URa, URa+1} + off` (absolute 64-bit code VA, typically rooted at `ULEPC {URa, URa+1}`), where `{URa, URa+1}` is an even-aligned 64-bit uniform register pair and `off = sImm * 4` is a signed byte offset (`sImm` is 56-bit signed across `[81:34]∥[23:16]`).
- Jumps for lanes where guard `@Pg` and `Pp` hold (supports divergent `@P0 JMXU` inside `BSSY`/`BSYNC` and `.U` uniform hint).  Does not write `RPC`.

## Measured behaviour

- **Absolute `{URa,URa+1} + off` formula & negative offsets (RTX 5090, GB202, sm_120):** 6/6 checks pass: `ULEPC + 0x30`, `(ULEPC + 0x20) + 0x20`, `(ULEPC + 0x60) + (-0x10)`, backward loop (3 iterations), divergent `@P0 JMXU` inside `BSSY`/`BSYNC` (lanes `0..15` jump, lanes `16..31` fall through), and `JMXU.U`.  ([`tests/asm_construct/probe_brxu_jmxu.py`](../../../tests/asm_construct/probe_brxu_jmxu.py), [`tests/asm_construct/test_jmx.py`](../../../tests/asm_construct/test_jmx.py), [`sm90/instr/jmxu.md`](../../sm90/instr/jmxu.md).)
- **`udp → cbu` scheduling hazard (RTX 5090, GB202, sm_120):** `UIADD3 → JMXU` requires >5 cycles of spacing (`stall=5` can read stale `URa`; 10 cycles passes cleanly).  ([`tests/asm_construct/probe_brxu_jmxu.py`](../../../tests/asm_construct/probe_brxu_jmxu.py).)

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/jmxu.md`](../../sm90/instr/jmxu.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (decoder: `tools/decode_jmx.py`, shared core in `decode_brx.py`), § Verified: JMXU is ABSOLUTE (`{URa,URa+1} + off`, RTX 5090, SM120) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| architecture note | [`sm90/arch/pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) | mentions `JMXU` 2× |
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `JMXU` 1× |
| architecture note | [`sm90/arch/encoding_classification.md`](../../sm90/arch/encoding_classification.md) | mentions `JMXU` 1× |
| decoder | [`tools/decode_brx.py`](../../../tools/decode_brx.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_jmx.py`](../../../tools/decode_jmx.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_brxu_jmxu.py`](../../../tests/asm_construct/probe_brxu_jmxu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_jmx.py`](../../../tests/asm_construct/test_jmx.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `jmxu_` | `0x1959` | `/DEPTH("nodepth"):depth /COND("nocond"):cond [!]:Pp :URa *:UR_offset` |
| `jmxu_rel_` *(ALT)* | `0x1959` | `/DEPTH("nodepth"):depth /COND("nocond"):cond [!]:Pp :URa *:UR_offset [/rel]` |

## Properties

| property | value(s) |
|---|---|
| `BRANCH_TARGET_INDEX` | `INDEX(URa)` |
| `BRANCH_TYPE` | `BRT_BRANCH` |
| `ILABEL_URa_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `MEM_SCBD` | `NON_BARRIER_INT_INST` |
| `MEM_SCBD_TYPE` | `BB_ENDING_INST` |
| `MIN_WAIT_NEEDED` | `5` |
| `PRED_INDEX` | `INDEX(Pp)` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_CBU` |

## Encoding

Bit map of the first layout (`jmxu_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [86:85] | `depth` | 2 | `depth` |
| [33:32] | `cond` | 2 | `cond` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [31:24] | `Ra` | 8 | `URa` |
| [81:34]+[23:16] | `sImm` | 56 | `UR_offset SCALE 4` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | 7 |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `jmxu_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid depth field value |
| `jmxu_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `jmxu_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `jmxu_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `jmxu_rel_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid depth field value |
| `jmxu_rel_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `jmxu_rel_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `jmxu_rel_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `cbu_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
