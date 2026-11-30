# USHF — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`USHF` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1299`, `0x1499`, `0x1899`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform funnel shift** — the uniform twin of `SHF`:
`USHF[.L|.R][.C|.W][.LO|.HI][.U32|.S32|.U64|.S64] URd, URa, URb|imm, URc` shifts the funnel
`{URc high, URa low}`.  `.LO`/`.HI` select which of the two result words is written, so a
plain `USHF` is a 32-bit operation over a wider funnel.  `.C` clamps the count to
`min(k, 32)`, `.W` wraps it (`k & 31`), and `.S32` sign-fills an arithmetic right shift.

The sm120 dump has three CLASSes: `URd, URa, URb, URc`; the same with an immediate count; and
one whose count is a register with the other source taken from the immediate `Sa` field.
Modifier fields: `dir` [76] (L/R), `cw` [75] (C/W), `fmt` [74:73] (U32/S32/U64/S64), `hilo`
[80] (LO/HI); the guard is the uniform predicate `UPg` at [14:12]/[15].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the two outer result words drop the cross-word funnel bits,
  unlike regular `SHF`: `L.LO = URa << n` (no `URc` bits shifted in) and `R.HI = URc >> n`
  (no `URa` bits), while `L.HI`/`R.LO` are full funnels.  Verified across `n=0..31`,
  discriminators, `.W` wrap, `.S32` and the immediate-shift form
  ([`sm90/instr/ushf.md`](../../sm90/instr/ushf.md) § Semantics,
  [`test_ushf.py`](../../../tests/asm_construct/test_ushf.py)).
- **RTX 5090 (GB202)** — pipe level: `USHF` is one of the logic/shift forms in the 46-form
  coupled-UDP sweep, where every representative takes exactly 261 clocks for 256 independent
  operations — one instruction per clock per subcore
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ushf.md`](../../sm90/instr/ushf.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `USHF` 4× |
| architecture note | [`sm100/instr/ushf.md`](../../sm100/instr/ushf.md) | mentions `USHF` 2× |
| architecture note | [`sm103/instr/ushf.md`](../../sm103/instr/ushf.md) | mentions `USHF` 2× |
| test / probe | [`tests/asm_construct/test_ushf.py`](../../../tests/asm_construct/test_ushf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_ublkcp_min.py`](../../../tests/asm_construct/probe_ublkcp_min.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ushf__URURUR_URURUR` | `0x1299` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :URd :URa :URb :URc` |
| `ushf__URURuI_URRI` | `0x1499` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :URd :URa :URb *:Sc` |
| `ushf__URuIUR_URIR` | `0x1899` | `[/dir] /CWMode("C"):cw [/fmt] /HILO("LO"):hilo :URd :URa *:Sb :URc` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@USHF_Ib_URc`, ``SIDL_NAMES@USHF_URb_Ic`, ``SIDL_NAMES@USHF_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ushf__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:76] | `memdesc` | 1 | `dir` |
| [75:75] | `sz` | 1 | `cw` |
| [74:73] | `space` | 2 | `fmt` |
| [80:80] | `ftz` | 1 | `hilo` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ushf__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushf__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ushf__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ushf__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ushf__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ushf__URURuI_URRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushf__URURuI_URRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ushf__URURuI_URRI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ushf__URURuI_URRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ushf__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ushf__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ushf__URuIUR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ushf__URuIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
