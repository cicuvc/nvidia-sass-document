# UMOV — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UMOV` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x882`, `0x1482`, `0x1c82`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform move:** `URd = URb` (`0x1c82`) or `URd = imm32` (`0x882`) — pure uniform data
movement with no arithmetic.  The sm120 dump adds 64-bit forms, `UMOV.64 {URd,URd+1} =
{URb,URb+1}` or `= imm64`, for four CLASSes in total (register, imm32, 64-bit register,
64-bit immediate); the sm_90 dump has only the two 32-bit ones.  The `size` field sits at
[80], and the 64-bit CLASSes require aligned `URd`/source pairs (`MISALIGNED_REG_ERROR`).
The guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the register and imm32 forms (opcodes `0x1c82`/`0x882`), the
  `.64` pair and the 64-bit immediate form all encode and execute
  ([`sm90/instr/umov.md`](../../sm90/instr/umov.md) § Semantics,
  [`test_umov.py`](../../../tests/asm_construct/test_umov.py)).
- **RTX 5090 (GB202)** — UMOV is the standard udp "settling" filler of the uniform tests: a
  dummy `UMOV` first read closes the gap between a `LDCU`-loaded UR and its first real
  consumer, and another sits between a udp producer and a GPR-pipe consumer
  ([`sm90/instr/umov.md`](../../sm90/instr/umov.md) § Semantics).
- **RTX 5090 (GB202)** — scalar `UMOV` and 64-bit `UMOV.64` each sustain one instruction per
  clock (0.975 inst/clock in the throughput table), so fixed UDP commit accepts at least two
  adjacent 32-bit words per clock
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).
- **RTX 5090 (GB202)** — an `UMOV UR4,44` producer followed by indexed MOV/HMMA shows the
  selector boundary at gaps 0--1 (old GPR group) versus gap 2 onward (new group), while an
  ordinary `IADD3` consuming `UR4` as data already sees the new value at gap 0 — a UDP-to-ALU
  forwarding path the indexed selector does not use
  ([`indexed_rf_topology.md`](../indexed_rf_topology.md) § Selector sampling and forwarding).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `umov_imm64_`.

Encodings/opcodes added on sm_120: `0x1482`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/umov.md`](../../sm90/instr/umov.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UMOV` 7× |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `UMOV` 6× |
| architecture note | [`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) | mentions `UMOV` 6× |
| decoder | [`tools/decode_usel_umov.py`](../../../tools/decode_usel_umov.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_umov.py`](../../../tests/asm_construct/test_umov.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/mbarrier_builtins_sm120.sass`](../../../tests/asm_construct/mbarrier_builtins_sm120.sass) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_fixed_r2ur_forward.py`](../../../tests/asm_construct/probe_fixed_r2ur_forward.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `umov_64__UR` | `0x1c82` | `[/size] :URd :URb` |
| `umov__UI` | `0x882` | `:URd *:Sb` |
| `umov__UR` | `0x1c82` | `:URd :URb` |
| `umov_imm64_` | `0x1482` | `[/size] :URd *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UMOV_Imm`, ``SIDL_NAMES@UMOV_Imm64`, ``SIDL_NAMES@UMOV_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`umov_64__UR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | *size |
| [23:16] | `Rd` | 8 | `URd` |
| [39:32] | `Rb` | 8 | `URb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `umov_64__UR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `umov_64__UR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `umov_64__UR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `umov_64__UR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `umov_64__UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `umov__UI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `umov__UI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `umov__UR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `umov__UR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `umov__UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `umov_imm64_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `umov_imm64_` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `umov_imm64_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
