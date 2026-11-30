# ULEA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`ULEA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1291`, `0x1491`, `0x1891`, **14 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform load-effective address:** a 32-bit address term built in a uniform register —
`URd = URb + (URc << scale)` (register form) or `URd = imm32 + (URc << scale)` (immediate
form).  `scaleU5` [79:75] is a shift count, so the shape is a base plus a scaled index; the
result feeds later uniform address arithmetic rather than addressing memory itself
([`sm90/instr/ulea.md`](../../sm90/instr/ulea.md) § Semantics).  It is the uniform twin of the
GPR [`LEA`](../../sm90/instr/lea.md).

14 CLASS over two opcodes: `0x1291` carries `URb`, `0x1891` a 32-bit immediate at [63:32].
Operand shape `ULEA[.HI|.LO][.X][.SX32] [UPu,] URd, [-]URa, [-]URb|Sb, URc, scale`; the `.X`
alternates add a `UPp` uniform-predicate input (`[!]` on it) and turn the source negates into
`[~]` inverts.  Fields: `hilo` [80] (`HI`/`LO`), `scaleU5` [79:75], `sz` [73] (`.SX32`),
`e` [72] (`[-]URa`), the paired uniform source at [71:64], `URd` [23:16], `URa` [31:24],
`UPu` [83:81], `UPp` [89:87].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the format's `URa` slot provably does not contribute:
  varying it `0..0x100` leaves the result unchanged.  Verified across scales `0..5` and
  several operand values, for both the register and the immediate form
  ([`sm90/instr/ulea.md`](../../sm90/instr/ulea.md) § Semantics,
  [`test_ulea.py`](../../../tests/asm_construct/test_ulea.py) header).
- **RTX 5090** — the `[-]` negates ([72] for `URa`, [63] for `URb`) do not act as a plain
  subtraction: both yield the same stable value and `URb` drops out of the sum.  The source
  note records this as an open question, not as semantics.
- **RTX 5090 (GB202, sm_120)** — `ULEA` is one of the forms in the 46-form fixed-UDP sweep's
  integer/address class (`ULEA`, `UCLEA`, `UIADD3`, `UIMAD.*`, `UIMNMX`, `UVIADD`,
  `UVIMNMX`), where 256 independent operations take exactly 261 clocks — one operation per
  clock ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
  The probe form is `ULEA.HI URd, UPT, UR8, UR9, UR10, 0x2`
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **Not measured on the sm_120 part**: the `.X`/`.SX32` combinations and the `.LO` variants;
  no probe isolates the source-negate form either.
- **RTX 5090 (GB202, sm_120)** — functional readback verified: `.LO`, `.HI`, `.HI.X` (with `~URa` inverting the combined shifted high word), and `.HI.SX32` ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **14** sm_90 CLASS variant(s) vs **14** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/ulea.md`](../../sm90/instr/ulea.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/arch/tmem_entry_fragment.md`](../../sm100/arch/tmem_entry_fragment.md) | mentions `ULEA` 4× |
| architecture note | [`sm100/arch/tmem_atexit_handler.md`](../../sm100/arch/tmem_atexit_handler.md) | mentions `ULEA` 3× |
| architecture note | [`sm100/instr/ulea.md`](../../sm100/instr/ulea.md) | mentions `ULEA` 2× |
| decoder | [`tools/decode_ulea.py`](../../../tools/decode_ulea.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_ulea.py`](../../../tests/asm_construct/test_ulea.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_tmem_layout_bank_timing.py`](../../../tests/asm_construct/probe_sm100_tmem_layout_bank_timing.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_tmem_layout_tomography.py`](../../../tests/asm_construct/probe_sm100_tmem_layout_tomography.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_sm100_tmem_modifier_sweep.py`](../../../tests/asm_construct/probe_sm100_tmem_modifier_sweep.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ulea_hi_imm__RRuI_RRI` | `0x1491` | `[/hilo] :URd :UPu [-] :URa :URb *:Sc *:scaleU5` |
| `ulea_hi_imm__RuIR_URIR` | `0x1891` | `[/hilo] :URd :UPu [-] :URa *:Sb :URc *:scaleU5` |
| `ulea_hi_imm_sx32__RuIR_URIUR` | `0x1891` | `[/hilo] [/sx32] :URd :UPu [-] :URa *:Sb *:scaleU5` |
| `ulea_hi_imm_sx32_x__RuIR_URIUR` | `0x1891` | `[/hilo] [/X] [/sx32] :URd :UPu [~] :URa *:Sb *:scaleU5 [!]:UPp` |
| `ulea_hi_imm_x__RRuI_RRI` | `0x1491` | `[/hilo] [/X] :URd :UPu [~] :URa :URb *:Sc *:scaleU5 [!]:UPp` |
| `ulea_hi_imm_x__RuIR_URIR` | `0x1891` | `[/hilo] [/X] :URd :UPu [~] :URa *:Sb :URc *:scaleU5 [!]:UPp` |
| `ulea_hi_noimm__URURUR_URURUR` | `0x1291` | `[/hilo] :URd :UPu [-] :URa [-] :URb :URc *:scaleU5` |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `0x1291` | `[/hilo] [/sx32] :URd :UPu [-] :URa [-] :URb *:scaleU5` |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `0x1291` | `[/hilo] [/X] [/sx32] :URd :UPu [~] :URa [~] :URb *:scaleU5 [!]:UPp` |
| `ulea_hi_noimm_x__URURUR_URURUR` | `0x1291` | `[/hilo] [/X] :URd :UPu [~] :URa [~] :URb :URc *:scaleU5 [!]:UPp` |
| `ulea_lo_imm__URuIUR_URIUR` | `0x1891` | `/LOOnly("LO"):hilo :URd :UPu [-] :URa *:Sb *:scaleU5` |
| `ulea_lo_imm_x__URuIUR_URIUR` | `0x1891` | `/LOOnly("LO"):hilo [/X] :URd :UPu [~] :URa *:Sb *:scaleU5 [!]:UPp` |
| `ulea_lo_noimm__URURUR_URURUR` | `0x1291` | `/LOOnly("LO"):hilo :URd :UPu [-] :URa [-] :URb *:scaleU5` |
| `ulea_lo_noimm_x__URURUR_URURUR` | `0x1291` | `/LOOnly("LO"):hilo [/X] :URd :UPu [~] :URa [~] :URb *:scaleU5 [!]:UPp` |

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
| `SIDL_NAME` | ``SIDL_NAMES@ULEA_Ib_URc`, ``SIDL_NAMES@ULEA_URb_Ic`, ``SIDL_NAMES@ULEA_URb_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ulea_hi_imm__RRuI_RRI`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | `hilo` |
| [74:74] | `watch` | 1 | 0 |
| [73:73] | `sz` | 1 | *0 |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | `UPu` |
| [31:24] | `Ra` | 8 | `URa` |
| [72:72] | `e` | 1 | URa@negate |
| [71:64] | `Ra_URc` | 8 | `URb` |
| [63:32] | `Ra_offset` | 32 | `Sc` |
| [79:75] | `scaleU5` | 5 | `scaleU5` |
| [89:87] | `Pp` | 3 | * 7 |
| [90:90] | `memdesc` | 1 | *1 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ulea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_imm__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_imm__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulea_hi_imm__RuIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_imm_sx32__RuIR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm_sx32__RuIR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm_sx32__RuIR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_imm_sx32_x__RuIR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm_sx32_x__RuIR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm_sx32_x__RuIR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm_x__RRuI_RRI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_imm_x__RRuI_RRI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_imm_x__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_imm_x__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_imm_x__RuIR_URIR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulea_hi_imm_x__RuIR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulea_hi_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `ulea_hi_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: URa-nB) |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `ulea_hi_noimm_sx32__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: URa-nB) |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `ulea_hi_noimm_sx32_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `ulea_hi_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_hi_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_hi_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_hi_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `ulea_hi_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_hi_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `ulea_hi_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |
| `ulea_lo_imm__URuIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_lo_imm__URuIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_lo_imm__URuIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_lo_imm_x__URuIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_lo_imm_x__URuIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_lo_imm_x__URuIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_lo_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_lo_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_lo_noimm__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_lo_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_lo_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: nA-URb) |
| `ulea_lo_noimm__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: URa-nB) |
| `ulea_lo_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ulea_lo_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ulea_lo_noimm_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ulea_lo_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ulea_lo_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: invA-URb) |
| `ulea_lo_noimm_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Ra-invB) |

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
