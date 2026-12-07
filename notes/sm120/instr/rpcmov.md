# RPCMOV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`RPCMOV` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `int_pipe`; opcode(s) `0x352`, `0x353`, `0x952`, `0x954`, `0x1d52`, `0x1d54`, **6 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**The only door to the return-PC register.**  `RPCMOV` moves between a GPR or uniform register and `RPC`,
the otherwise-unreachable return-PC slot that `CALL`/`RET` maintain.  Six CLASSes in the sm_120 dump: read
one half into a GPR — `RPCMOV.32 Rd, Rpc.LO|Rpc.HI`, opcode `0x353`, `IDEST_SIZE = 32`; write one half from
a GPR, a uniform register or an immediate (`0x352` and the `URb`/immediate siblings); or write the whole
`Rpc` from an immediate (`0x954`, `Sb` = 55 bits at [80:34]+[23:16] with `SCALE 4`, the same shape as
`CALL.ABS`) or from a uniform-register pair (`0x1d54`).  The 64-bit destination is `RPCONLY`: there is no
64-bit read CLASS, so a 64-bit read is two 32-bit `Rpc.LO`/`Rpc.HI` reads
([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Semantics).  `INST_TYPE_COUPLED_MATH` on `int_pipe`, with
`src_rel_sb`/`dst_wr_sb` pinned `*7` and `MIN_WAIT_NEEDED` 0/6 — RPC is not itself a scoreboarded register.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `CALL.ABS` with a GPR target writes `RPC` = the VA of the `CALL`
  instruction itself, so the return address is `RPC + 0x10`; a callee returns with
  `RET.ABS.NODEC {RpcPair}, 0x10` (skip the call) or `, 0x0` (re-execute the site)
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — the ABS uniform-register and immediate target forms execute the call but do **not** populate
  `RPC`: `RPCMOV` in their callee reads changing launch residue on sm_120 and stable zero on H20/sm_90,
  independent of INC/NOINC; `CALL.REL` likewise never writes it
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — `RPC` is a single register, not a stack: nesting overwrites it (`RET_DEPTH.DEC` restores no
  outer value), a half-warp-divergent `CALL.ABS` gives each executing group its own view (the same site VA,
  both return correctly), and with no active call `RPCMOV.32` reads `0` or residue without trapping
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § Empirical).
- **RTX 5090** — visible writers, measured with a `0x12345000` sentinel, one candidate op, 16 NOPs and one
  `Rpc.LO` read: `WARPSYNC.ALL`, `BSYNC`, `BRX R`, `JMX R`, `RET R` and `CALL.ABS R` leave `RPC` = that
  instruction's PC; `BREAK`, `YIELD` and `NANOSLEEP 0` leave the next instruction's PC; `BRA`, `JMP imm`,
  `BRXU`, `JMXU`, `RET UR`, `CALL.ABS UR` and `CALL.ABS imm` preserve the sentinel.  Scheduling must honour
  the whole `RPC_WRITERS` set and its 9-cycle resource dependency
  ([`rpcmov.md`](../../sm90/instr/rpcmov.md) § `RPC_WRITERS` latency set).
- **RTX 5090** — results are consumed like any `int_pipe` result: re-claiming an already-used barrier
  (`wr=0` on top of an outstanding `LDCU`) lets one `req={0}` cover all outstanding claims on it, which is
  how the breakpoint handler waits both ([`AGENTS.md`](../../../AGENTS.md) § Assembler).
- **sm_120a / CUTLASS 4.9 / CUDA 13.4 toolchain, not a hardware timing probe:** the FP8 blockwise GEMM
  binary contains two identical `RPCMOV.32 Rpc.LO,RGPR` → `CS2R` → `IMAD` → `R2UR` →
  `RPCMOV.32 RGPR,Rpc.LO` sequences.  ptxas gives the writer `[7:7:{}:6:1]`, the intervening
  instructions 5+5+1 cycles, and the read an issue distance of **17 cycles**.  The scheduler therefore
  has a configured `TRUE(RPC[0])` gap of 17 only for
  `rpcmov_dstPc_ → rpcmov_srcPc_`; `Rpc.HI` and the immediate/uniform writer forms remain unmeasured.

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **6** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `CXb`, `Const`, `rpcmov_dstPc_CXb_`, `rpcmov_dstPc_const_`.

sm_90-only encodings: `0x1b52`, `0x1b54`, `0xb52`, `0xb54`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/rpcmov.md`](../../sm90/instr/rpcmov.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Empirical (sm_120, `sassdbg/probe_callheap2.py` / `probe_callheap3.py`) — Evidence `sm90-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`alulite_latency.md`](../alulite_latency.md) | ALU-Lite GPR/predicate latency and bypass boundaries |
| pipe evidence | [`aluheavy_latency.md`](../aluheavy_latency.md) | ALU-Heavy latency matrix and cross-leaf bypasses |
| pipe evidence | [`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) | continuous-chain issue-to-use cycles for the fixed pipelines |
| architecture note | [`sm100/instr/rpcmov.md`](../../sm100/instr/rpcmov.md) | mentions `RPCMOV` 2× |
| architecture note | [`sm103/instr/rpcmov.md`](../../sm103/instr/rpcmov.md) | mentions `RPCMOV` 2× |
| architecture note | [`sm107/instr/rpcmov.md`](../../sm107/instr/rpcmov.md) | mentions `RPCMOV` 2× |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_warpcode.py`](../../../tests/asm_construct/test_warpcode.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `rpcmov_dstPc64__Imm` | `0x954` | `[/sz] RPCONLY:Rpc *:Sb` |
| `rpcmov_dstPc64__URb` | `0x1d54` | `[/sz] RPCONLY:Rpc :URb` |
| `rpcmov_dstPc_` | `0x352` | `[/sz] PC_REG:RpcN :Rb` |
| `rpcmov_dstPc_URb_` | `0x1d52` | `[/sz] PC_REG:RpcN :URb` |
| `rpcmov_dstPc_imm_` | `0x952` | `[/sz] PC_REG:RpcN *:Sb` |
| `rpcmov_srcPc_` | `0x353` | `[/sz] :Rd PC_REG:RpcN` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Rb_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32`, `55`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0`, `6` |
| `SIDL_NAME` | ``SIDL_NAMES@RPCMOV_dstPc`, ``SIDL_NAMES@RPCMOV_dstPc64_I`, ``SIDL_NAMES@RPCMOV_dstPc64_URb`, ``SIDL_NAMES@RPCMOV_dstPc_URb`, ``SIDL_NAMES@RPCMOV_dstPc_imm`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`rpcmov_dstPc64__Imm`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:34]+[23:16] | `Sb` | 55 | `Sb SCALE 4` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `rpcmov_dstPc64__Imm` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `rpcmov_dstPc64__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `rpcmov_dstPc64__URb` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `rpcmov_dstPc64__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `rpcmov_dstPc_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `rpcmov_dstPc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `rpcmov_dstPc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `rpcmov_dstPc_URb_` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `rpcmov_dstPc_URb_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `rpcmov_dstPc_imm_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `rpcmov_srcPc_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `rpcmov_srcPc_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `int_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `RPCMOV` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/rpcmov.md`](../../sm90/instr/rpcmov.md) (`Evidence: sm90-silicon`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm70`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.

- Measure the same-half write→read gap for `Rpc.HI` and for immediate/uniform-register RPC writers.
<!-- generated:isa-notes:end -->
