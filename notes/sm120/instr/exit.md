# EXIT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`EXIT` — `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, compute pipe(s) `cbu_pipe`; opcode(s) `0x94d`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Thread terminator:** `@Pg EXIT{.KEEPREFCOUNT|.PREEMPTED}{.NO_ATEXIT} [Pp]` puts the guarded
lanes into the `MEXITED` state and stops them fetching; exiting lanes also leave the
convergence-barrier participant sets, so a later `BSYNC` no longer waits on them.  There is no
target and no register operand: `Pg` [14:12]/[15] is the distributed guard and `Pp`
[89:87]/[90] an optional predicate operand, printed only when it is not `PT`.  The `mode`
field [85:84] selects `.KEEPREFCOUNT` (exit without decrementing the CGA/resource refcount),
`.PREEMPTED` (the preemption exit path) or is invalid at 3; `no_atexit` [86] suppresses the
optional per-warp at-exit handler (`ATEXIT_PC`, a `CBU_STATE` slot).

The sm120 dump keeps the single `exit_` CLASS on `cbu_pipe` with
`INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, `BRANCH_TYPE = BRT_BRANCHOUT`,
`MEM_SCBD_TYPE = BB_ENDING_INST`, and pins `src_rel_sb`/`dst_wr_sb` to 7 (fixed latency, no
variable scoreboard).  On the sm_90 side EXIT is a member of both `GMMA_SCOREBOARD_READERS` and
`CGABAR_READERS`, so a thread cannot retire while its warpgroup-MMA or cluster-barrier work is
outstanding ([`sm90/instr/exit.md`](../../sm90/instr/exit.md) § Latency / scheduling).

## Measured behaviour

- **SM120 (2026-08)** — a partial-warp `@P0 EXIT` (tid<16) leaves the survivors reading
  `MACTIVE = 0xFFFF0000` with the exited lanes in `MEXITED = 0xFFFF`; `MATEXIT` stays
  `0xFFFFFFFF` and the other lane-state slots (`MKILL`, `MCOLLECTIVE`) stay `0x0`
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: CBU_STATE slots empirically).
- **SM120 (2026-09)** — an ordinary compute launch has no readable at-exit target: `ATEXIT_PC`
  reads `0x0000000000000000` both before *and* after lanes 0..15 exit, while `MEXITED` moves
  `0x00000000` → `0x0000ffff`; `.NO_ATEXIT` therefore suppresses a path whose PC is only
  meaningful when privileged driver machinery installed it
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: ordinary compute `EXIT` has
  no readable ATEXIT target).
- **SM120** — that handler slot is hardware write-protected from user SASS:
  `BMOV ATEXIT_PC.LO, src` faults ILLEGAL_INSTRUCTION (715) although the encoding is legal
  ([`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) § Verified: TRAP_RETURN_PC /
  ATEXIT_PC are WRITE-PROTECTED).
- **GB20x (sm_120)** — in a graphics shader the operand-less `EXIT` commits the GPR-staged
  colour/depth through fixed-function state: no SASS epilogue follows (the next slots were
  padding `BRA 0x0; NOP`), replacing it with `EXIT.NO_ATEXIT` did not change pixels, and
  patching the post-EXIT slots to store still did not affect the result; a dynamic
  `gl_FragDepth` is consumed after `EXIT` from a compiler-selected GPR (`R5` with one colour
  output, `R9` with two) ([`sm75/instr/exit.md`](../../sm75/instr/exit.md) § Graphics-observed
  semantics).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/exit.md`](../../sm90/instr/exit.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (decoder: `tools/decode_exit.py`) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| architecture note | [`sm90/arch/cbu_state.md`](../../sm90/arch/cbu_state.md) | mentions `EXIT` 18× |
| architecture note | [`sm100/arch/tmem_atexit_handler.md`](../../sm100/arch/tmem_atexit_handler.md) | mentions `EXIT` 15× |
| architecture note | [`sm75/instr/exit.md`](../../sm75/instr/exit.md) | mentions `EXIT` 8× |
| decoder | [`tools/decode_exit.py`](../../../tools/decode_exit.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_bmov.py`](../../../tools/decode_bmov.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_errbar.py`](../../../tools/decode_errbar.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_atexit_pc.py`](../../../tests/asm_construct/probe_atexit_pc.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/mbarrier_builtins_sm120.sass`](../../../tests/asm_construct/mbarrier_builtins_sm120.sass) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `exit_` | `0x94d` | `/EXIT_MODE("noexit_mode"):mode /NO_ATEXIT("nono_atexit"):no_atexit [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `BRANCH_TYPE` | `BRT_BRANCHOUT` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` |
| `MEM_SCBD` | `NON_BARRIER_INT_INST` |
| `MEM_SCBD_TYPE` | `BB_ENDING_INST` |
| `MIN_WAIT_NEEDED` | `5` |
| `PRED_INDEX` | `INDEX(Pp)` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_CBU` |

## Encoding

Bit map of the first layout (`exit_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [85:84] | `mode` | 2 | `mode` |
| [86:86] | `depth` | 1 | `no_atexit` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | 7 |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `exit_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid mode field value |
| `exit_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `exit_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Disallowed combination for shader |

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
