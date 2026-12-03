# DEPBAR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`DEPBAR` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fe_pipe`; opcode(s) `0x91a`, `0x1d1a`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Dependency barrier — a *counted* scoreboard wait.**  `DEPBAR.LE SBn, m {, S}` blocks issue
until scoreboard `SBn`'s outstanding count is `≤ m` **and** every scoreboard in the bitset
`S` drains to 0; the dump rejects `SBn ∈ S` and an invalid `sbidx`
(`ILLEGAL_INSTR_ENCODING_ERROR`).  A `req_bit_set` mask can only say "wait until SBn == 0",
so this is the partial drain software-pipelined async copies need; `DEPBAR {S}` drains the
listed scoreboards and `DEPBAR.ALL` drains all.

Four CLASSes: `depbar__LE`, `depbar__noLE`, `depbar_all_` (`0x91a`) and `depbar_ur_`
(`0x1d1a`, count from a uniform register — URb [39:32], S-list [53:48]).  Fields `le`[47],
`sbidx`[46:44], `cnt`[43:38], `scoreboard_list`[37:32]; `src_rel_sb`/`dst_wr_sb` pinned to
7 (DEPBAR never owns a scoreboard), and `batch_t=3` is illegal (`TABLES_opex_1`).

## Measured behaviour

- **GB202 (sm_120)** — counted wait verified without LDGSTS, bookkeeping SB0 with `wr=SB0`
  ops (2 MUFU ~18 cyc + 1 cold LDG ~500-1000 cyc = counter 3): `DEPBAR.LE SB0, 3` and
  `SB0, 1` both returned in ~10 cyc with the load still in flight (stale result), while
  `SB0, 0` waited ~500-1000 cyc for a valid result, like a `req={0}` consumer
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § Verified: silicon-verified, SM120).
- **SM120** — the `S` list forces 0 even when the LE part is satisfied (`DEPBAR.LE SB0, 63,
  {1}` waited for an SB1 load); `DEPBAR {S}` is a pure force-0 drain; `depbar_ur_` was
  verified with UR=0 (drains) versus UR=1 (proceeds early).
- **SM120** — sweeping `m` MUFU (~18 cyc) + `n` cold LDG (~330-370 cyc) gives a step
  function: ~10 cyc (DEPBAR+CS2R overhead) whenever `imm >= n`, ~330-370 cyc whenever
  `imm < n`, since the MUFUs have already drained
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § DEPBAR.LE immediate sweep).
- **GB202** — the `cp.async` lowering is 1:1 and counts **groups, not copies**: groups of
  4/1/2 copies emit `DEPBAR.LE SB0, 0x2/0x1/0x0` for `wait_group 2/1/0`, so `cnt` equals the
  `wait_group` argument.  Partial waits retire groups in order (`LE SB0,2` extended only by a
  slow position 0, `LE SB0,0` by any) and capacity is 54 committed incomplete groups per
  warp, the 55th stalling for the oldest; SB0/SB1 are independently accounted (108 total, 54
  each) and the counter increments per dynamic converged group, not per static commit PC
  ([`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) § The cp.async / LDGSTS pipeline).

## sm_90 ↔ sm_120

Present in both dumps: **4** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/depbar.md`](../../sm90/instr/depbar.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § The cp.async / LDGSTS pipeline (verified, `tests/depbar_test.cu`), § Partial waits retire committed groups in order (SM120 silicon), § Verified: silicon-verified LE partial-drain semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | fixed scalar admission depths and the mixed-leaf matrix |
| architecture note | [`sm90/arch/wgmma.md`](../../sm90/arch/wgmma.md) | mentions `DEPBAR` 33× |
| architecture note | [`CONTROL_CODES.md`](../../CONTROL_CODES.md) | mentions `DEPBAR` 8× |
| architecture note | [`sm90/arch/pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) | mentions `DEPBAR` 5× |
| test / probe | [`tests/asm_construct/test_depbar.py`](../../../tests/asm_construct/test_depbar.py) | exercises the instruction (presence only) |
| test / probe | [`tests/depbar_test.cu`](../../../tests/depbar_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_result_forward.py`](../../../tests/asm_construct/probe_hgmma_result_forward.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_hgmma_rf_write_port.py`](../../../tests/asm_construct/probe_hgmma_rf_write_port.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `depbar__LE` | `0x91a` | `[/le] Scoreboard:sbidx *:cnt BITSET(6/0x0000):scoreboard_list` |
| `depbar__noLE` | `0x91a` | `BITSET(6/0x0000):scoreboard_list` |
| `depbar_all_` *(ALT)* | `0x91a` | `[/le]` |
| `depbar_ur_` | `0x1d1a` | `[/le] Scoreboard:sbidx :URb BITSET(6/0x0000):scoreboard_list` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `4` |
| `SIDL_NAME` | ``SIDL_NAMES@DEPBAR_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`depbar__LE`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [47:47] | `le` | 1 | *le |
| [46:44] | `sbidx` | 3 | `sbidx` |
| [43:38] | `cnt` | 6 | `cnt` |
| [37:32] | `scoreboard_list` | 6 | `scoreboard_list` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | 7 |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `depbar__LE` | `ILLEGAL_INSTR_ENCODING_ERROR` | In DEPBAR.LE s, m, S, the scoreboard s cannot be in the set of scorboards S |
| `depbar__LE` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sbidx field value |
| `depbar__LE` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `depbar__noLE` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `depbar_all_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `depbar_ur_` | `ILLEGAL_INSTR_ENCODING_ERROR` | In DEPBAR.LE s, m, S, the scoreboard s cannot be in the set of scorboards S |
| `depbar_ur_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sbidx field value |
| `depbar_ur_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `depbar_ur_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fe_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
