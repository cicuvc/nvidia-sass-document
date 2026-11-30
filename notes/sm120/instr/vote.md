# VOTE — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`VOTE` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x806`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Warp-wide vote / ballot.**  `VOTE[.ALL|.ANY|.EQ] Rd, Pu, [!]Pp` reduces the per-lane
source predicate `Pp` across the warp's active lanes and produces **both** a 32-bit ballot
mask in `Rd` (bit `i` = lane `i`'s `Pp`) **and** the vote boolean in predicate `Pu`.
`voteop`[73:72] picks the `Pu` reduction — ALL=0 (AND), ANY=1 (OR), EQ=2 (all active lanes
equal), INVALID3=3 (illegal, `ILLEGAL_INSTR_ENCODING_ERROR`) — while `Rd` is always the
ballot mask regardless of mode; either destination may be a sink (`Rd`=RZ, `Pu`=PT, then
omitted from the text).  The PTX `membermask` is dropped (as with `MATCH`), so the vote runs
over the hardware active-lane mask; `Pp` can be negated (`!Pp`) via bit[90].

Single CLASS `vote_`, opcode `0x806`, `Rd`[23:16], `Pu`[83:81], `Pnz`[89:87] (the *input*
predicate), `Pg` guard [14:12]/[15].  `int_pipe`, `INST_TYPE_COUPLED_MATH` with
`src_rel_sb`/`dst_wr_sb` pinned to 7 — fixed latency, no variable scoreboard.  ptxas emits
`VOTE.ANY Rd, PT, p` for `__ballot_sync`, `VOTE.ANY/ALL/EQ Pu, p` for
`__any`/`__all`/`__uni_sync`; only one destination is ever used in practice.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the ballot mask is per-active-lane: tid<16 gives
  0x0000FFFF, odd lanes 0xAAAAAAAA, all-true 0xFFFFFFFF, and `!P0` 0xFFFF0000; inside
  `@P2(tid<16)` with `P0 = tid<8` the mask is 0x000000FF, so inactive lanes never vote
  ([`sm90/instr/vote.md`](../../sm90/instr/vote.md) § Verified: silicon-verified semantics
  (SM120), probe [`test_vote.py`](../../../tests/asm_construct/test_vote.py)).
- **RTX 5090** — the reductions match the mode: `VOTE.ALL Pu` is AND (0 for tid<16, 1 for
  all-true), `VOTE.ANY Pu` is OR, `VOTE.EQ Pu` is all-active-equal.
- **RTX 5090** — latency discipline: `Pu` needs ~8-16 NOP of cross-pipe delay before an `@P`
  consumer (the same rule as `ELECT`), and an ISETP feeding `Pp` needs stall=13 because of
  the CBU predicate latency ([`sm90/instr/vote.md`](../../sm90/instr/vote.md) § Verified
  encodings / silicon-verified semantics).
- **RTX 5090** — placement: VOTE is a fixed-pipe, non-arithmetic helper, listed with
  `CS2R`/`IDE`/`LEPC`/`RPCMOV` as deliberately excluded from the GB202 scalar-math leaf
  catalog ([`../scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § Scope and
  method).  Decoder: [`decode_vote.py`](../../../tools/decode_vote.py).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/vote.md`](../../sm90/instr/vote.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified PTX→SASS), § Verified encodings (sm_90, CUDA 13.1), § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/instr/vote.md`](../../sm100/instr/vote.md) | mentions `VOTE` 2× |
| architecture note | [`sm103/instr/vote.md`](../../sm103/instr/vote.md) | mentions `VOTE` 2× |
| architecture note | [`sm107/instr/vote.md`](../../sm107/instr/vote.md) | mentions `VOTE` 2× |
| decoder | [`tools/decode_vote.py`](../../../tools/decode_vote.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_voteu.py`](../../../tools/decode_voteu.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_vote.py`](../../../tests/asm_construct/test_vote.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_voteu.py`](../../../tests/asm_construct/test_voteu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/voteu_test.cu`](../../../tests/voteu_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `vote_` | `0x806` | `[/voteop] :Rd :Pu [!]:Pp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`vote_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:72] | `memType` | 2 | `voteop` |
| [23:16] | `Rd` | 8 | `Rd` |
| [83:81] | `Pu` | 3 | `Pu` |
| [89:87] | `Pp` | 3 | `Pp` |
| [90:90] | `memdesc` | 1 | Pp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `vote_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid voteop field value |
| `vote_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `vote_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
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
