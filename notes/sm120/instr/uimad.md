# UIMAD — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UIMAD` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x12a4`, `0x12a5`, `0x12a6`, `0x14a4`, `0x18a4`, `0x18a5`, `0x18a6`, **14 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform integer multiply-add** — `IMAD`'s uniform twin, with signed (`S32`) sources:
`UIMAD.LO` (`0x12a4`) gives `(a*b + c) & 0xFFFFFFFF`; `UIMAD.HI` (`0x12a6`) puts the addend in
the high word, `high32(signed64(a)*signed64(b)) + c`; `UIMAD.WIDE` (`0x12a5`) writes the UR
pair `{URd,URd+1} = signed64(a)*signed64(b) + signed64(c)`.  The sm120 dump carries 14
CLASSes: the three widths, their immediate-source variants (middle source or addend), and
`.X` overlays that consume carry predicates (`UPp`) and invert the addend instead of negating
it.  Fields: `fmt` [73] (S32), addend negate [75].

The bare `UIMAD` spelling is the LO variant (`0x12a4`): the assembler encodes bare and
`.LO` to the same word, and cuobjdump/nvdisasm print `0x12a4` without a suffix while
`0x12a6` always prints `.HI` — verified with the sm_120 toolchain
([`sm90/instr/uimad.md`](../../sm90/instr/uimad.md) § Semantics, § History,
[`uimad_spelling_probe.py`](../../../tools/probes/uimad_spelling_probe.py)).  The sm_120
dump's FORMAT defaults suggest the opposite (a `("LO")` default on the LO class, none on
HI), so a decoder must follow the disassembler, not that annotation.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — LO/HI/WIDE signed behaviour verified: `0xFFFFFFFF * 2` gives
  LO `0xFFFFFFFE` and HI `0xFFFFFFFF`; HI adds to the high word; WIDE computes
  `0x12345678 * 0x9ABCDEF0` as `0xF8CC93D6242D2080`; the immediate forms work
  ([`sm90/instr/uimad.md`](../../sm90/instr/uimad.md) § Semantics,
  [`test_uimad.py`](../../../tests/asm_construct/test_uimad.py)).
- **RTX 5090 (GB202)** — `UIMAD.LO` and `UIMAD.WIDE` each sustain 0.975 inst/clock, and
  `UIMAD.WIDE` keeps that slope although its result is a two-word pair
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202)** — `UIMAD.WIDE` is the four-source row control: `UR8`-`UR11` are
  collected at one instruction per clock, whereas `UR8, UR13, UR18, UR19` occupy three rows
  and take approximately three clocks per instruction
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Uniform RF is organized as 20 rows of
  four 32-bit words).

## sm_90 ↔ sm_120

Present in both dumps: **10** sm_90 CLASS variant(s) vs **14** sm_120 CLASS variant(s).

Encodings/opcodes added on sm_120: `0x12a6`, `0x18a6`.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uimad.md`](../../sm90/instr/uimad.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/uimad.md`](../../sm100/instr/uimad.md) | mentions `UIMAD` 2× |
| architecture note | [`sm103/instr/uimad.md`](../../sm103/instr/uimad.md) | mentions `UIMAD` 2× |
| architecture note | [`sm107/instr/uimad.md`](../../sm107/instr/uimad.md) | mentions `UIMAD` 2× |
| test / probe | [`tests/asm_construct/test_uimad.py`](../../../tests/asm_construct/test_uimad.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uimad__URURUR_URURUR` | `0x12a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt :URd :URa :URb [-] :URc` |
| `uimad__URURsI_URURI` | `0x14a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt :URd :URa :URb *:Sc` |
| `uimad__URsIUR_URIUR` | `0x18a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt :URd :URa *:Sb [-] :URc` |
| `uimad_hi__URURUR_URURUR` | `0x12a6` | `[/wide] /FMT("S32"):fmt :URd :UPu :URa :URb [-] :URc` |
| `uimad_hi__URsIUR_URIUR` | `0x18a6` | `[/wide] /FMT("S32"):fmt :URd :UPu :URa *:Sb [-] :URc` |
| `uimad_hi_x__URURUR_URURUR` | `0x12a6` | `[/wide] /FMT("S32"):fmt [/X] :URd :UPu :URa :URb [~] :URc [!]:UPp` |
| `uimad_hi_x__URsIUR_URIUR` | `0x18a6` | `[/wide] /FMT("S32"):fmt [/X] :URd :UPu :URa *:Sb [~] :URc [!]:UPp` |
| `uimad_wide__URURUR_URURUR` | `0x12a5` | `[/wide] /FMT("S32"):fmt :URd :UPu :URa :URb [-] :URc` |
| `uimad_wide__URsIUR_URIUR` | `0x18a5` | `[/wide] /FMT("S32"):fmt :URd :UPu :URa *:Sb [-] :URc` |
| `uimad_wide_x__URURUR_URURUR` | `0x12a5` | `[/wide] /FMT("S32"):fmt [/X] :URd :UPu :URa :URb [~] :URc [!]:UPp` |
| `uimad_wide_x__URsIUR_URIUR` | `0x18a5` | `[/wide] /FMT("S32"):fmt [/X] :URd :UPu :URa *:Sb [~] :URc [!]:UPp` |
| `uimad_x__URURUR_URURUR` | `0x12a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :URd :URa :URb [~] :URc [!]:UPp` |
| `uimad_x__URURsI_URURI` | `0x14a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :URd :URa :URb *:Sc [!]:UPp` |
| `uimad_x__URsIUR_URIUR` | `0x18a4` | `/LOOnly("LO"):wide /FMT("S32"):fmt [/X] :URd :URa *:Sb [~] :URc [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `ILABEL_URc_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `ISRC_C_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UIMAD_HI_Ib_URc`, ``SIDL_NAMES@UIMAD_HI_URb_URc`, ``SIDL_NAMES@UIMAD_Ib_URc`, ``SIDL_NAMES@UIMAD_URb_Ic`, ``SIDL_NAMES@UIMAD_URb_URc`, … (+2) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uimad__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:73] | `sz` | 1 | `fmt` |
| [74:74] | `watch` | 1 | 0 |
| [23:16] | `Rd` | 8 | `URd` |
| [83:81] | `Pu` | 3 | *7 |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [71:64] | `Ra_URc` | 8 | `URc` |
| [75:75] | `sz` | 1 | URc@negate |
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
| `uimad__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad__URURsI_URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_hi__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_hi__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_hi__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_hi__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_hi__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_hi__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_hi__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_hi__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_hi__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_hi__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_hi__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_hi_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_hi_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_hi_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_hi_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_hi_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_hi_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_hi_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_hi_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_hi_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_hi_x__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_hi_x__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_wide__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_wide__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimad_wide__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_wide__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_wide__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_wide__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_wide__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_wide__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_wide__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimad_wide__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_wide__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_wide__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_wide__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_wide_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_wide_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimad_wide_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_wide_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_wide_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_wide_x__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_wide_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_wide_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_wide_x__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimad_wide_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_wide_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_wide_x__URsIUR_URIUR` | `MISALIGNED_REG_ERROR` | Uniform register Sc is misaligned |
| `uimad_wide_x__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_x__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_x__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_x__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_x__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_x__URURsI_URURI` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimad_x__URURsI_URURI` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimad_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimad_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimad_x__URsIUR_URIUR` | `OOR_REG_ERROR` | Uniform register Sc is out of range |
| `uimad_x__URsIUR_URIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
