# UISETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UISETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x128c`, `0x188c`, **16 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform integer set-predicate:** `@UPg UISETP.<icmp>[.<bop>] UPu, UPv, URa, URb, [!]UPp`
compares two uniform registers — or a uniform register against an `Sb` immediate — and writes
uniform predicates.  `icmp` [78:76] is the 8-value `ICmpAll` enum (`F LT EQ LE GT NE GE T`),
`bop` [75:74] is AND/OR/XOR with INVALID3 illegal, `fmt` is 2 bits split over [80] and [73] and
selects U32/S32, `UPu` is [83:81], `UPv` [86:84], and `UPp` [89:87]/[90] is the Bop input.
Two shapes: the `_simple` alternates drop the Bop and `UPv`, the full form writes
`UPu = comp bop UPp` and `UPv = !comp bop UPp`.  There is no register destination, so [23:16]
is unused.

16 CLASS: full/simple × register/immediate × plain/`_64`; the `_64` ones take aligned 64-bit
uniform pairs and add `MISALIGNED_REG_ERROR` for `URa`/`Sb`, while the `optional_upr`
alternates make `UPp` optional through `/ex`.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`.  Present
on sm_90 with the same operand shapes and opcodes
([`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Variant overview).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — all 8 `icmp` modes (F/LT/EQ/LE/GT/NE/GE/T) × 3 input sets, the
  full-form bop/UPp matrix (11 cases incl. `!UPp`) and immediate operands are silicon-verified by
  [`test_uisetp.py`](../../../tests/asm_construct/test_uisetp.py) — see
  [`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Semantics.
- **RTX 5090** — a UISETP-written uniform predicate is not reliably readable by the **first**
  udp consumer; one dummy udp read (a second UISETP using `UPp=UP0`, result discarded) settles
  it, exactly like LDCU-loaded uniform registers (same section).
- **RTX 5090** — only udp instructions with a `UniformPredicate` guard (e.g. `UMOV`) can consume
  uniform predicates; `@UP0 MOV32I` would encode a GPR predicate instead (same section).
- **RTX 5090** — one of the 46 coupled-UDP forms: 256 independent operations in exactly 261
  clocks, `T(N) = N + 5`, and it is one of the eight mnemonics in the mixed stream
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Still open on the sm_120 part** — the 64-bit (`.U64`/`.S64`) forms pass the direction tests
  (signed negatives, high-word differences) but some equal/low-word cases return unexpected
  results (e.g. `EQ(5,5)=0`, `LT(5,5)=1`); the source note files that as an open question, not
  as semantics ([`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — 64-bit `UISETP.LT.{S64,U64}` verified on signed/unsigned boundary pairs (`0x8000000000000000` vs `0x7fffffffffffffff`, equal high / differing low) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **8** sm_90 CLASS variant(s) vs **16** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uisetp.md`](../../sm90/instr/uisetp.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/instr/uisetp.md`](../../sm100/instr/uisetp.md) | mentions `UISETP` 2× |
| architecture note | [`sm103/instr/uisetp.md`](../../sm103/instr/uisetp.md) | mentions `UISETP` 2× |
| architecture note | [`sm107/instr/uisetp.md`](../../sm107/instr/uisetp.md) | mentions `UISETP` 2× |
| decoder | [`tools/decode_uisetp.py`](../../../tools/decode_uisetp.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_uisetp.py`](../../../tests/asm_construct/test_uisetp.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ublkcp_multicast.py`](../../../tests/asm_construct/test_ublkcp_multicast.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uisetp_64__URURUR_URURUR` | `0x128c` | `[/icmp] [/fmt] [/bop] :UPu :UPv :URa :URb [!]:UPp` |
| `uisetp_64__URsIUR_URIR` | `0x188c` | `[/icmp] [/fmt] [/bop] :UPu :UPv :URa *:Sb [!]:UPp` |
| `uisetp_64_optional_upr__URURUR_URURUR` | `0x128c` | `[/icmp] [/fmt] [/bop] [/ex] :UPu :UPv :URa :URb [!]:UPp [!]:UPr` |
| `uisetp_64_optional_upr__URsIUR_URIR` | `0x188c` | `[/icmp] [/fmt] [/bop] [/ex] :UPu :UPv :URa *:Sb [!]:UPp [!]:UPr` |
| `uisetp_64_simple__URURUR_URURUR` *(ALT)* | `0x128c` | `[/icmp] [/fmt] :UPu :URa :URb` |
| `uisetp_64_simple__URsIUR_URIR` *(ALT)* | `0x188c` | `[/icmp] [/fmt] :UPu :URa *:Sb` |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` *(ALT)* | `0x128c` | `[/icmp] [/fmt] [/ex] :UPu :URa :URb [!]:UPr` |
| `uisetp_64_simple_optional_upr__URsIUR_URIR` *(ALT)* | `0x188c` | `[/icmp] [/fmt] [/ex] :UPu :URa *:Sb [!]:UPr` |
| `uisetp__URURUR_URURUR` | `0x128c` | `[/icmp] /FMT("S32"):fmt [/bop] :UPu :UPv :URa :URb [!]:UPp` |
| `uisetp__URsIUR_URIR` | `0x188c` | `[/icmp] /FMT("S32"):fmt [/bop] :UPu :UPv :URa *:Sb [!]:UPp` |
| `uisetp_optional_upr__URURUR_URURUR` | `0x128c` | `[/icmp] /FMT("S32"):fmt [/bop] [/ex] :UPu :UPv :URa :URb [!]:UPp [!]:UPr` |
| `uisetp_optional_upr__URsIUR_URIR` | `0x188c` | `[/icmp] /FMT("S32"):fmt [/bop] [/ex] :UPu :UPv :URa *:Sb [!]:UPp [!]:UPr` |
| `uisetp_simple__URURUR_URURUR` *(ALT)* | `0x128c` | `[/icmp] /FMT("S32"):fmt :UPu :URa :URb` |
| `uisetp_simple__URsIUR_URIR` *(ALT)* | `0x188c` | `[/icmp] /FMT("S32"):fmt :UPu :URa *:Sb` |
| `uisetp_simple_optional_upr__URURUR_URURUR` *(ALT)* | `0x128c` | `[/icmp] /FMT("S32"):fmt [/ex] :UPu :URa :URb [!]:UPr` |
| `uisetp_simple_optional_upr__URsIUR_URIR` *(ALT)* | `0x188c` | `[/icmp] /FMT("S32"):fmt [/ex] :UPu :URa *:Sb [!]:UPr` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UISETP_Ib`, ``SIDL_NAMES@UISETP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uisetp_64__URURUR_URURUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [78:76] | `dstfmt` | 3 | `icmp` |
| [80:80]+[73:73] | `fmt` | 2 | *fmt |
| [75:74] | `iswzA` | 2 | `bop` |
| [72:72] | `e` | 1 | 0 |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [31:24] | `Ra` | 8 | `URa` |
| [39:32] | `Rb` | 8 | `URb` |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [70:68] | `Pr` | 3 | * 7 |
| [71:71] | `bval` | 1 | *0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uisetp_64__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_64__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uisetp_64__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_64__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64__URsIUR_URIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_64_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_optional_upr__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_64_optional_upr__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uisetp_64_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_64_optional_upr__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_optional_upr__URsIUR_URIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_simple__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_simple__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_simple__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_64_simple__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uisetp_64_simple__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_simple__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_simple__URsIUR_URIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_simple__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uisetp_64_simple_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_64_simple_optional_upr__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_64_simple_optional_upr__URsIUR_URIR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uisetp_64_simple_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `uisetp_optional_upr__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_simple__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_simple__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_simple__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_simple__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_simple__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_simple_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_simple_optional_upr__URURUR_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uisetp_simple_optional_upr__URURUR_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uisetp_simple_optional_upr__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uisetp_simple_optional_upr__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
