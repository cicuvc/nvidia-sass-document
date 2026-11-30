# CLMAD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`CLMAD` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `fma64lite_pipe`; opcode(s) `0x22c`, `0x1c2c`, `0x1e2c`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Carry-less (GF(2)[x]) multiply-add:** multiply is XOR-of-shifts and "add" is XOR, the GPU
analogue of x86 `PCLMULQDQ` (CRC, AES-GCM/GHASH, GF(2ᵏ) crypto).  For unsigned 64-bit operands

```
tmp[127:0] = a ⊗ b            # 64x64 -> 128, no carries
d          = tmp[63:0] ⊕ c    # .LO
           = tmp[127:64] ⊕ c  # .HI
```

`.hilo` is bit [77] (`LO = 0`, `HI = 1`), and all four operands are 64-bit register pairs
(`IDEST/ISRC_A/B/C_SIZE = 64`, even-aligned, ≠R254)
([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Semantics (PTX `clmad.mode.u64 d, a, b, c`)).

The dumped sm_120 encoding has **3 CLASS**: `RRR` 0x22c, `RUR` 0x1c2c (uniform `URb`) and
`RRU` 0x1e2c (uniform `URc`); the four const-bank shapes of the sm_90 table are gone.  sm_120
also spells out `MASK_INSTR_PREDICATE = (1)` and retypes the instruction
`INST_TYPE_DECOUPLED_RD_WR_SCBD` / `$VQ_FP64` (this note's *Properties* table).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the GF(2)[x] model is silicon-verified: 3⊗3 = 5 (not 9, which
  separates it from an integer multiply), FFFF..FF ⊗ FFFF..FF = 5555..55, low/high halves of
  random 64-bit pairs, and `{Rc,Rc+1}` XOR accumulation all match
  `clmad.lo/hi.u64`; the hilo bit sits at instruction bit [77]
  ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — CLMAD is variable-latency despite its fixed-pipe family: the assembled test
  needs a write scoreboard (`wr`) with the consumers `req`-ing it — the first attempt with a
  plain stall read garbage.  The working schedule was load `wr=SB1`, CLMAD `wr=SB2`, result
  `STG req={1,2}` ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — `.LO` is not a hidden default: the instruction must be written with an
  explicit `.LO`/`.HI` ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Verified: silicon-verified semantics (SM120)).
- **RTX 5090** — CLMAD.LO shares the redirectable path with DADD/DMUL/DFMA: a nominal gap of
  **20** in the fine stall-1 NOP stream, but a *non-monotonic phase window* in the coarse
  layout — fresh at one shorter layout and stale again at a longer nominal gap — permanently
  fresh only from 56 in the tested sweep
  ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Isolated unsafe-schedule observations).
- **RTX 5090** — CLMAD adds exactly +128 to the `fp64` NCU counter, i.e. it shares the exposed
  FP64 execution domain although its arithmetic is integer carry-less multiply
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § FP64 pipe).
- **Not measured**: the const-bank forms (no ptxas or assembler vector exists for them) and
  whether a `.LO`+`.HI` pair is ever fused
  ([`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **7** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

sm_90-only operand shapes (absent on sm_120): `RCR_RCR`, `RCxR_RCxR`, `RRC_RRC`, `RRCx_RRCx`.

sm_90-only encodings: `0x162c`, `0x1a2c`, `0x62c`, `0xa2c`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/clmad.md`](../../sm90/instr/clmad.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (PTX `clmad.mode.u64 d, a, b, c`), § Constructed encodings (SYNTHETIC — round-trip only, not silicon-verified), § Verified: silicon-verified semantics (SM120) — Evidence `sm120-silicon`, Tier confidence `high`, Last verified `unknown` |
| pipe evidence | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | FP64/CLMAD redirected completion and visibility |
| architecture note | [`fixed_pipeline_forwarding_latency_zh.md`](../fixed_pipeline_forwarding_latency_zh.md) | mentions `CLMAD` 4× |
| architecture note | [`fp64_redirect_latency.md`](../fp64_redirect_latency.md) | mentions `CLMAD` 3× |
| architecture note | [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) | mentions `CLMAD` 3× |
| decoder | [`tools/decode_clmad.py`](../../../tools/decode_clmad.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_clmad_idp.py`](../../../tests/asm_construct/test_clmad_idp.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fp64_latency.py`](../../../tests/asm_construct/probe_fp64_latency.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm80_pipe_occupancy.py`](../../../tests/asm_construct/probe_sm80_pipe_occupancy.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `clmad__RRR_RRR` | `0x22c` | `[/hilo] :Rd :Ra :Rb :Rc` |
| `clmad__RRU_RRU` | `0x1e2c` | `[/hilo] :Rd :Ra :Rb :URc` |
| `clmad__RUR_RUR` | `0x1c2c` | `[/hilo] :Rd :Ra :URb :Rc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `64` |
| `ILABEL_Ra_SIZE` | `64` |
| `ILABEL_Rb_SIZE` | `64` |
| `ILABEL_Rc_SIZE` | `64` |
| `ILABEL_URb_SIZE` | `64` |
| `ILABEL_URc_SIZE` | `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `64` |
| `ISRC_B_SIZE` | `64` |
| `ISRC_C_SIZE` | `64` |
| `MASK_INSTR_PREDICATE` | `(1)` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@CLMAD_Rb_Rc`, ``SIDL_NAMES@CLMAD_Rb_URc`, ``SIDL_NAMES@CLMAD_URb_Rc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_FP64` |

## Encoding

Bit map of the first layout (`clmad__RRR_RRR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [77:77] | `ntz` | 1 | `hilo` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [39:32] | `Rb` | 8 | `Rb` |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `clmad__RRR_RRR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `clmad__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `clmad__RRR_RRR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `clmad__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `clmad__RRR_RRR` | `OOR_REG_ERROR` | Register Rb is out of range |
| `clmad__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `clmad__RRR_RRR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `clmad__RRR_RRR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `clmad__RRR_RRR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `clmad__RRU_RRU` | `OOR_REG_ERROR` | Register Rd is out of range |
| `clmad__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `clmad__RRU_RRU` | `OOR_REG_ERROR` | Register Ra is out of range |
| `clmad__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `clmad__RRU_RRU` | `OOR_REG_ERROR` | Register Rb is out of range |
| `clmad__RRU_RRU` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `clmad__RRU_RRU` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `clmad__RRU_RRU` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `clmad__RRU_RRU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `clmad__RUR_RUR` | `OOR_REG_ERROR` | Register Rd is out of range |
| `clmad__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `clmad__RUR_RUR` | `OOR_REG_ERROR` | Register Ra is out of range |
| `clmad__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `clmad__RUR_RUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `clmad__RUR_RUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `clmad__RUR_RUR` | `OOR_REG_ERROR` | Register Rc is out of range |
| `clmad__RUR_RUR` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `clmad__RUR_RUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `fma64lite_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm107`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
