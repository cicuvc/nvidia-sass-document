# USGXT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`USGXT` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x129a`, `0x189a`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform sign/zero-extend from a bit position:** take the low `N` bits of `URa` and extend
them to 32 bits, where `N` is the third operand — `URb` on `0x129a`, a 32-bit immediate on
`0x189a`.  `fmt` [73] selects the extension (`S32` sign-extend is the default, `.U32`
zero-extends) and `cw` [75] the width handling (`.C` clamp is the default: `N` is unmasked
and `N >= 32` returns `URa` unchanged; `.W` wraps, `N mod 32`).  `N = 0` gives 0
([`sm90/instr/usgxt.md`](../../sm90/instr/usgxt.md) § Semantics,
[`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) header).  It is the uniform
twin of [`SGXT`](../../sm90/instr/sgxt.md), at the same mode-bit positions.

2 CLASS in the sm120 dump; fields `URd` [23:16], `URa` [31:24], `URb` [39:32], `cw` at [75],
`fmt` at [73].  The dump raises `OOR_REG_ERROR` for `URd`/`URa`, and for `Sb` as well on the
register form.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the semantics are identical to `SGXT`: 16 cases including
  the immediate form — sign and zero extension, `N = 0` → 0, clamp `N >= 32` → `URa`
  unchanged, wrap `N mod 32` (`32` → 0, `33` → 1)
  ([`sm90/instr/usgxt.md`](../../sm90/instr/usgxt.md) § Semantics,
  [`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) header).
- **RTX 5090** — the assembler reproduces the five reference vectors for the same form
  (`USGXT UR4, UR6, UR8` = `0x000000080604729a`, with `cw` at [75] and `fmt` at [73] being
  the only differences between `.C`/`.W`/`.U32` spellings;
  [`tools/decode_usgxt_uflo.py`](../../../tools/decode_usgxt_uflo.py),
  [`test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py)).
- **RTX 5090 (GB202, sm_120)** — `USGXT` is in the 46-form fixed-UDP sweep's logic/shift row
  (`ULOP/ULOP3`, `USHF`, `USHL`, `USHR`, `USGXT`, `UPRMT`): 256 independent operations take
  exactly 261 clocks, one operation per clock
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Not measured**: the `Sb`-immediate form's full range and the error paths; only one
  immediate vector was exercised.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.S32` sign-extend vs `.U32` zero-extend of low `width` bits, `.C` clamp-at-32 vs `.W` wrap-mod-32 ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **2** sm_90 CLASS variant(s) vs **2** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/usgxt.md`](../../sm90/instr/usgxt.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/usgxt.md`](../../sm100/instr/usgxt.md) | mentions `USGXT` 2× |
| architecture note | [`sm103/instr/usgxt.md`](../../sm103/instr/usgxt.md) | mentions `USGXT` 2× |
| architecture note | [`sm107/instr/usgxt.md`](../../sm107/instr/usgxt.md) | mentions `USGXT` 2× |
| decoder | [`tools/decode_usgxt_uflo.py`](../../../tools/decode_usgxt_uflo.py) | bit-exact decode against real encodings |
| decoder | [`tools/decode_sgxt.py`](../../../tools/decode_sgxt.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_usgxt.py`](../../../tests/asm_construct/test_usgxt.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `usgxt__URURUR_UUU` | `0x129a` | `/CWMode("C"):cw /FMT("S32"):fmt :URd :URa :URb` |
| `usgxt__URuIUR_URIR` | `0x189a` | `/CWMode("C"):cw /FMT("S32"):fmt :URd :URa *:Sb` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@USGXT_Ib`, ``SIDL_NAMES@USGXT_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`usgxt__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [75:75] | `sz` | 1 | `cw` |
| [73:73] | `sz` | 1 | `fmt` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `usgxt__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usgxt__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usgxt__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usgxt__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usgxt__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `usgxt__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `usgxt__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
