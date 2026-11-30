# S2UR — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`S2UR` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x9c3`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Special register → uniform register:** `S2UR URd, SRa` writes the special register selected by
the 8-bit index `SRa[79:72]` into uniform register `URd`; it is the uniform-datapath sibling of
`S2R`, used when the SR value is warp-uniform (`blockIdx`, `SR_CgaCtaId`) and consumed on the
uniform datapath ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).  It is decoupled
— `INST_TYPE_DECOUPLED_RD_WR_SCBD` on `udp_pipe`, `VIRTUAL_QUEUE = $VQ_SR2UR` — so a consumer
waits the write scoreboard instead of padding; `IDEST_SIZE`/`ISRC_A_SIZE` are 32 and
`MIN_WAIT_NEEDED` is 1.

1 CLASS in the sm120 dump (`s2ur_`, one opcode), `URd` 8-bit at [23:16] and `SRa` at [79:72], with
`dst_wr_sb` the write scoreboard; conditions are a `URd` range check and the rule that special
registers 84/85 (`SR_ESR_PC`/`_HI`) must not be read in user mode.  In the sm_90 latency file
`S2UR` sits in `R2UR_S2UR`/`OP_R2UR` with URd-producer latency 1 (`VQ_SR2UR`), so unlike `R2UR` it
needs nothing beyond its scoreboard.  Not every SR read uses it: `clock()`/`clock64()` lower to
`CS2R`, and `blockDim`/`gridDim` usually come from the constant bank.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `SR_CTAID.X` tracks the block index and is identical to the `S2R`
  read in every probed configuration, `SR_CTAID.Y` is 0 at grid Y=1, `SR_CLOCKLO` is nonzero, and
  `SR_LANEID` reads a per-warp value
  ([`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) § Semantics).
- **RTX 5090** — a harness caveat rather than an instruction fact: the per-block store had to use
  a fixed address because the GPR-pipe `S2R`/`IMAD` addressing path races, `IMAD`'s result
  scoreboard being pinned `*7`.
- **RTX 5090** — no throughput number covers `S2UR`: the one-op/clock uniform sweep in
  [`../udp_urf_topology.md`](../udp_urf_topology.md) is stated for the coupled scalar UDP class,
  and the note says its results must not be applied to the decoupled producers (`R2UR`,
  `S2UR`/`CS2UR`, `REDUX`, `LDCU`) merely because their pipe label is `udp_pipe`.
- **RTX 5090** — the result value is what is silicon-verified; dependent-latency behaviour comes
  from the latency tables and is not re-measured, and no host has measured `S2UR` on sm_90 silicon.

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/s2ur.md`](../../sm90/instr/s2ur.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings (sm_90, libcublasLt.so) — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/arch/tmem_atexit_handler.md`](../../sm100/arch/tmem_atexit_handler.md) | mentions `S2UR` 2× |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `S2UR` 2× |
| architecture note | [`sm100/instr/s2ur.md`](../../sm100/instr/s2ur.md) | mentions `S2UR` 2× |
| decoder | [`tools/decode_s2r_s2ur.py`](../../../tools/decode_s2r_s2ur.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_s2ur.py`](../../../tests/asm_construct/test_s2ur.py) | exercises the instruction (presence only) |
| test / probe | [`tests/s2ur_test.cu`](../../../tests/s2ur_test.cu) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_tmem_layout_bank_timing.py`](../../../tests/asm_construct/probe_sm100_tmem_layout_bank_timing.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_tmem_layout_tomography.py`](../../../tests/asm_construct/probe_sm100_tmem_layout_tomography.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `s2ur_` | `0x9c3` | `:URd SpecialRegister:SRa` |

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
| `VIRTUAL_QUEUE` | `$VQ_SR2UR` |

## Encoding

Bit map of the first layout (`s2ur_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `URd` |
| [79:72] | `imm8` | 8 | `SRa` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `s2ur_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Special registers 84 and 85 should not be read in user mode |
| `s2ur_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `s2ur_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `not recorded in this note`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm75`, `sm80`, `sm89`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
