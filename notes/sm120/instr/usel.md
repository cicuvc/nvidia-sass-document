# USEL — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`USEL` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1287`, `0x1487`, `0x1887`, `0x1c87`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform conditional select:** `URd = UPp ? URa : URb` (register form, `0x1287`) or
`URd = UPp ? URa : imm32` (immediate form, `0x1887`); `[!]UPp` inverts the selector
([90]), `URd` is [23:16], `URa` [31:24], `UPp` [89:87], and the 32-bit immediate of the
immediate form sits in the `Ra_offset` slot [63:32].  The `.64` CLASSes on `0x1c87`
(register pair) and `0x1487` (immediate) move the same select to an even-aligned 64-bit
pair; their immediate operand is a 33-bit `Sb` at [64:32], and every `.64` CLASS raises
`MISALIGNED_REG_ERROR` for `URd`, `URa` and `URb`
([`sm90/instr/usel.md`](../../sm90/instr/usel.md) § Semantics, § Bit layout,
[`test_usel.py`](../../../tests/asm_construct/test_usel.py) header).

4 CLASS total in the sm120 dump.  Uniform twin of [`SEL`](../../sm90/instr/sel.md); the
uniform floating-point select is a different mnemonic (`UFSEL`).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the 32-bit form `URd = UPp ? URa : URb|imm` is correct on
  both paths, and so is the `[!]UPp` negation
  ([`sm90/instr/usel.md`](../../sm90/instr/usel.md) § Semantics,
  [`test_usel.py`](../../../tests/asm_construct/test_usel.py) header).
- **RTX 5090** — the 64-bit **register** form has a quirk: with `UPp = 1` it selects the
  `{URa,URa+1}` pair correctly, but with `UPp = 0` the result is `{URb, URb}` — the high
  word duplicates the low word and `URb+1` is never read.  The 64-bit **immediate** form is
  correct on both paths (`UPp = 0` → `{imm, 0}`).  The quirk is recorded on the false path
  of `USEL.64` only; the note does not explain it.
- **RTX 5090** — the assembler reproduces the register, immediate and `!UP0` vectors as well
  as both `.64` forms (`USEL UR4, UR6, UR8, UP0` = `0x0000000806047287`,
  `USEL.64 {UR4,5}, {UR6,7}, {UR8,9}, UP0` = `0x0000000806047c87`;
  [`tools/decode_usel_umov.py`](../../../tools/decode_usel_umov.py),
  [`test_usel.py`](../../../tests/asm_construct/test_usel.py)).
- **Not measured**: throughput or issue cost — `USEL` is not one of the 46 swept UDP forms,
  so only its result values are silicon-verified.

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes added on sm_120: `URIR`, `UUU`.

Encodings/opcodes added on sm_120: `0x1487`, `0x1c87`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/usel.md`](../../sm90/instr/usel.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/usel.md`](../../sm100/instr/usel.md) | mentions `USEL` 2× |
| architecture note | [`sm103/instr/usel.md`](../../sm103/instr/usel.md) | mentions `USEL` 2× |
| architecture note | [`sm107/instr/usel.md`](../../sm107/instr/usel.md) | mentions `USEL` 2× |
| decoder | [`tools/decode_usel_umov.py`](../../../tools/decode_usel_umov.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_usel.py`](../../../tests/asm_construct/test_usel.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `usel_64__URIR` | `0x1487` | `[/size] :URd :URa *:Sb [!]:UPp` |
| `usel_64__UUU` | `0x1c87` | `[/size] :URd :URa :URb [!]:UPp` |
| `usel__URURUR_UUU` | `0x1287` | `:URd :URa :URb [!]:UPp` |
| `usel__URuIUR_URIR` | `0x1887` | `:URd :URa *:Sb [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_URa_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `33`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@USEL64_Ib`, ``SIDL_NAMES@USEL64_URb`, ``SIDL_NAMES@USEL_Ib`, ``SIDL_NAMES@USEL_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`usel_64__URIR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [64:32] | `Sb` | 33 | `Sb` |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `usel_64__URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usel_64__URIR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `usel_64__URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usel_64__URIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `usel_64__URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usel_64__UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usel_64__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `usel_64__UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usel_64__UUU` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `usel_64__UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usel_64__UUU` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `usel_64__UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usel__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usel__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usel__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usel__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usel__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
