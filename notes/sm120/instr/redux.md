# REDUX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`REDUX` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x3c4`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Warp-wide integer reduction into a uniform register.**  `REDUX URd, Ra` reduces the
per-lane source `Ra` across the warp's *active* lanes in one instruction and writes the
warp-uniform result to `URd`; it is the SASS lowering of PTX `redux.sync`
(`__reduce_{add,min,max,and,or,xor}_sync`).  `op`[80:78] selects AND=0 (the default, so a
bare `REDUX` means AND), OR=1, XOR=2, SUM=3, MIN=4, MAX=5; 6 and 7 are illegal
(`ILLEGAL_INSTR_ENCODING_ERROR`).  `sz`[73] = U32=0 (hidden) / S32=1 is only meaningful for
MIN/MAX, where it picks the signed versus unsigned compare.  The PTX `membermask` is
dropped — there is no mask operand, only the hardware active-lane mask.

Single CLASS `redux_`, opcode `0x3c4`, `URd`[21:16] (6-bit uniform dest), `Ra`[31:24]
(per-lane source, ≠ R254), `dst_wr_sb`[112:110].  It is `INST_TYPE_DECOUPLED_RD_WR_SCBD`
with `VIRTUAL_QUEUE = $VQ_REDUX`, so the `udp_pipe` label is nominal: the producer is
decoupled and its consumer must wait the write scoreboard, not stall cycles.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — direct SASS verification with lane values 1..32 gives
  AND = 0, OR = 0x3F, XOR = 32, SUM = 528, MIN.U32 = 1, MAX.U32 = 32; a 16-lane warp SUMS to
  136 and a `@P1`-guarded reduction over 8 live lanes SUMS to 492, i.e. only active lanes
  contribute ([`test_redux.py`](../../../tests/asm_construct/test_redux.py), comment
  "Direct SASS verification on sm_120 / RTX 5090").
- **RTX 5090** — signedness lives in `sz`, not in `op`: with lane 0 = 0x80000000 and the
  other lanes = their lane ids, MIN.U32 = 1 and MAX.U32 = 0x80000000 while MIN.S32 =
  0x80000000 and MAX.S32 = 31.
- **RTX 5090** — the result is delivered through the write scoreboard, not fixed latency:
  the probe claims SB2 on the REDUX and makes the first `MOV Rd, UR16` consumer wait it with
  `req={2}`.
- **No latency or cadence measurement is recorded** for REDUX: the sm_90 reference note is
  encoding-only and rated low confidence, and the RTX 5090 `udp_pipe` throughput results
  (0.975 inst/clock) are explicitly stated **not** to apply to decoupled REDUX merely because
  of the shared pipe name ([`sm90/instr/redux.md`](../../sm90/instr/redux.md) § Conclusion;
  [`../udp_urf_topology.md`](../udp_urf_topology.md) § What `udp_pipe` includes).  Decoder:
  [`decode_redux.py`](../../../tools/decode_redux.py).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/redux.md`](../../sm90/instr/redux.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified PTX→SASS), § Verified encodings (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/credux.md`](../../sm100/instr/credux.md) | mentions `REDUX` 8× |
| architecture note | [`sm100/arch/tcgen05_alloc_exclusive.md`](../../sm100/arch/tcgen05_alloc_exclusive.md) | mentions `REDUX` 3× |
| architecture note | [`sm100/instr/redux.md`](../../sm100/instr/redux.md) | mentions `REDUX` 2× |
| decoder | [`tools/decode_redux.py`](../../../tools/decode_redux.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_redux.py`](../../../tests/asm_construct/test_redux.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/tcgen05_alloc_multiwarp_v1_sm100.sass`](../../../tests/asm_construct/tcgen05_alloc_multiwarp_v1_sm100.sass) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/tcgen05_alloc_multiwarp_v2_sm100.sass`](../../../tests/asm_construct/tcgen05_alloc_multiwarp_v2_sm100.sass) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/tcgen05_alloc_sm100.sass`](../../../tests/asm_construct/tcgen05_alloc_sm100.sass) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `redux_` | `0x3c4` | `/REDUX_OP("AND"):op /FMT("U32"):sz :URd :Ra` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_Ra_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_REDUX` |

## Encoding

Bit map of the first layout (`redux_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:78] | `mode` | 3 | `op` |
| [73:73] | `sz` | 1 | `sz` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `redux_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redux_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `redux_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redux_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
