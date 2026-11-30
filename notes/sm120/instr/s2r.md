# S2R — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`S2R` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x919`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Read special register into a GPR:** `S2R Rd, SRa` copies the hardware special register
selected by the 8-bit `SRa` index [79:72] into the 32-bit `Rd` [23:16] (`Rd` ≠ R254 and
≤ MAX_REG−1).  Opcode `0x919`, `mio_pipe`, `$VQ_UNORDERED`,
`INST_TYPE_DECOUPLED_RD_WR_SCBD`: the read is **variable-latency** and signals completion
through a write scoreboard (`dst_wr_sb`/`src_rel_sb` are real `VarLatOperandEnc` fields), so a
consumer must wait the claimed barrier rather than rely on stall cycles.

The index map is the useful half of the instruction: 0 `SR_LANEID`, 33/34/35 `SR_TID.X/Y/Z`,
37/38/39 `SR_CTAID.X/Y/Z` (note the gap at 36), 56–60 the `SR_EQ/LT/LE/GT/GEMASK` lanemasks,
67 `SR_VIRTUALSMID`, 52–55 `SR_LWINLO/SWINSZ/LMEMLOSZ/LMEMHIOFF`, 136 `SR_CgaCtaId`.  Indices
84/85 (`SR_ESR_PC`/`_HI`) are trap-mode only and raise an error in user mode.  Not every SR
read is S2R: `clock()`/`clock64()` use the coupled `CS2R` (0x805) on `SR_CLOCKLO/HI`
([`sm90/instr/s2r.md`](../../sm90/instr/s2r.md) § Semantics, § SpecialRegister index map).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — without the scoreboard wait the S2R result is garbage and a
  store address computed from it faulted (700): ptxas emits `S2R R7, SR_TID.X &wr=0x0` and the
  **first consumer** waits `&req={0}`.  The working hand-built sequence is
  `S2R R2, SR_TID.X;[0:7:{}:5:1]` followed by `IADD3 R5, R2, R2, RZ;[7:7:{0}:5:1]`; after the
  fix per-thread `SR_TID.X` reads 0..7 correctly, and the wait belongs on the first consumer,
  not on the eventual store ([`../encoding-addressing.md`](../encoding-addressing.md) § 11. S2R
  special-register reads need a write scoreboard).
- **RTX 5090 (GB202, sm_120)** — the same scoreboard rule is what `tests/asm_construct/test_s2r.py`
  demonstrates end-to-end: claiming `wr=SB0` on the S2R and waiting `req={0}` in the consumer
  makes per-lane thread-id addressing in hand-built ELFs work
  ([`../../../tests/asm_construct/test_s2r.py`](../../../tests/asm_construct/test_s2r.py)).
- **GB20x (sm_120)** — a fragment S2R patch found no address-like special register: candidate
  direct-CBE address (21/22), circular-queue address (98/99) and invocation/TTU metadata
  (29/133) all read zero, while the positive control reading `SR_LANEID`/`SR_TID.X` produced
  nonzero per-lane values ([`sm75/instr/s2r.md`](../../sm75/instr/s2r.md) § Graphics-observed
  semantics).
- **Not measured** — there is no per-SR latency or throughput table on any part; the
  write-scoreboard rule above is the only published timing constraint, and out-of-range or
  unnamed SR indices remain untested
  ([`sm90/instr/s2r.md`](../../sm90/instr/s2r.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/s2r.md`](../../sm90/instr/s2r.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90, CUDA 13.1) — Evidence `sm120-silicon`, Tier confidence `low`, Last verified `unknown` |
| architecture note | [`encoding-addressing.md`](../encoding-addressing.md) | mentions `S2R` 7× |
| architecture note | [`sm100/arch/tmem_atexit_handler.md`](../../sm100/arch/tmem_atexit_handler.md) | mentions `S2R` 4× |
| architecture note | [`sm75/instr/s2r.md`](../../sm75/instr/s2r.md) | mentions `S2R` 4× |
| decoder | [`tools/decode_cs2r.py`](../../../tools/decode_cs2r.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_s2r_s2ur.py`](../../../tools/decode_s2r_s2ur.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_s2r.py`](../../../tests/asm_construct/test_s2r.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_scaling.py`](../../../tests/asm_construct/probe_adu_scaling.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_atexit_pc.py`](../../../tests/asm_construct/probe_atexit_pc.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `s2r_` | `0x919` | `:Rd SpecialRegister:SRa` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_UNORDERED` |

## Encoding

Bit map of the first layout (`s2r_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `Rd` |
| [79:72] | `imm8` | 8 | `SRa` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `s2r_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Special registers 84 and 85 should not be read in user mode |
| `s2r_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `s2r_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
