# NOP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`NOP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fe_pipe`; opcode(s) `0x918`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Front-end no-operation:** `NOP` is the one instruction with no operands at all — the sm_120
dump has a single CLASS `nop_` = `0x918` whose FORMAT is literally `-` (no source, no
destination, no data modifier), on `fe_pipe`, `INST_TYPE_COUPLED_MATH`, with `MEM_SCBD = NONE`
and `MIN_WAIT_NEEDED = 0` ([`sm90/instr/nop.md`](../../sm90/instr/nop.md) § Semantics,
§ Variants).  Its only legal-encoding condition is the scheduler one —
`ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` for an invalid `batch_t`/`usched_info` pair.

What is left on the instruction is the control word: `Pg` [14:12]/`Pg_not` [15], the wait mask
`req_bit_set` [121:116], `opex` [124:122]∥[109:105], `pm_pred` [103:102], with
`src_rel_sb`/`dst_wr_sb` pinned to 7.  `fe_pipe` writes **no register** — NOP, DEPBAR, PMTRIG,
STP and CSMTEST are consumers only, so there is no forwarding edge into or out of the pipe
([`pipe_forward_survey.md`](../../sm90/arch/pipe_forward_survey.md) § Pipes in scope).  That
makes the wait mask NOP's one functional use: ptxas emits `ld.acquire.cta` as a strong `LDG`
immediately followed by a `NOP` whose `req_bit_set` is the load's own write scoreboard, turning
the no-op into an issue-order fence
([`memory_order_cta.md`](../../sm90/arch/memory_order_cta.md) § Acquire load — exact
implementation (resolved)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the wait-mask form really stalls the warp: `ld.acquire.cta`
  lowers to `LDG.E.STRONG.SM` + `NOP`, and the NOP's wait bit equals the load's `wr_sb` in every
  kernel (`SB3` → `001000`, `SB2` → `000100`); it holds the entire warp's instruction issue until
  that scoreboard drains, so independent relaxation loads *and* stores behind it also wait
  ([`memory_order_cta.md`](../../sm90/arch/memory_order_cta.md) § Acquire load — exact
  implementation (resolved)).
- **RTX 5090 (GB202, sm_120)** — a NOP stream is the issue-floor reference of the latency probes:
  independent FFMA/FMUL/FADD chains measure 6.18 cyc/op, "identical to the NOP baseline"
  ([`sm90/instr/ffma.md`](../../sm90/instr/ffma.md) § Empirical latency & throughput (SM120,
  2026-08)).
- **RTX 5090 (GB202, sm_120)** — NOP filler is the code-size unit of the icache probes: 16 bytes
  per instruction and a 128-byte request granularity, so a 62.5 KiB loop of 3997 NOP + 3
  loop-control instructions is 132000 dynamic instructions in 16612 `sm__icc_requests` cycles,
  i.e. 7.95 instructions per request ([`icache_topology.md`](../icache_topology.md) § Line size).
- **RTX 5090 (GB202, sm_120)** — a same-subcore NOP contender is not a compute contender: it
  barely slows an arithmetic victim, which is why the conflict probe replaces it with a
  never-written-predicate-guarded copy of the same instruction
  ([`subcore_compute_conflict.md`](../subcore_compute_conflict.md) § Why NOP alone is not an
  adequate control).
- **H100 (GH100, sm_90)** — NOP sustains 1.01 clocks/instruction with `yield=0` and 2.01 with
  `yield=1` (`fe_pipe`, no datapath); the yield switch costs the same one cycle as FFMA
  ([`h100_fixed_pipeline.md`](../../sm90/arch/h100_fixed_pipeline.md) § Solo pipe rates).
- **Not measured** on either host: the marginal cost of a NOP that carries `req`/scoreboard waits
  against a bare NOP — the rates above are NOP-only streams whose NOPs carry no wait mask.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/nop.md`](../../sm90/instr/nop.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Empirical notes — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`fixed_admission_depth.md`](../fixed_admission_depth.md) | fixed scalar admission depths and the mixed-leaf matrix |
| architecture note | [`sm90/arch/memory_order_cta.md`](../../sm90/arch/memory_order_cta.md) | mentions `NOP` 21× |
| architecture note | [`sm100/arch/tcgen05_as_collector_gap.md`](../../sm100/arch/tcgen05_as_collector_gap.md) | mentions `NOP` 17× |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `NOP` 9× |
| test / probe | [`tests/acq_fold_test.cu`](../../../tests/acq_fold_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_aluheavy_latency.py`](../../../tests/asm_construct/probe_aluheavy_latency.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `nop_` | `0x918` | `-` |

## Properties

| property | value(s) |
|---|---|
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`nop_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `nop_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
