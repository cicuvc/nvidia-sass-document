# UIMNMX — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UIMNMX` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1285`, `0x1885`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath integer min/max with two predicate results:** `UPu, UPv, URd, URa, (URb|Sb),
[!]UPp, [!]UPq`. Field map: two leading predicate slots `Pu` [83:81] and `cop` [86:84], destination
`URd` [23:16], sources `URa` [31:24] and `URb` [39:32] or a 32-bit immediate in [63:32], the
min/max selector `Pp` [89:87] with a negate bit at [90], and the force-select input `Pq` [79:77]
with a negate bit at [80]. `fmt` (slot `space`, [74:73]) picks the width — U32/S32 in the 32-bit
CLASSes (default S32), U64/S64 in the `_64` ones — giving eight CLASSes: {32-bit, `_64`} ×
{three-register, immediate} × {two-predicate, `_nopred`}; `_64` raises `IDEST_SIZE`/`ISRC_*` to 64
and adds the dump's own `MISALIGNED_REG_ERROR` conditions for aligned uniform pairs. `udp_pipe`.

Matches the 6-operand Blackwell scalar `IMNMX` semantics exactly:
`comp = (URa <= URb) | UPq`; `UPp = 1` (`UPT`, MIN) selects `URd = comp ? URa : URb` and
`UPp = 0` (`!UPT`, MAX) selects `URd = comp ? URb : URa`; `UPu` reports "`URa` is the selected
source" (`comp` when `UPp = 1`, `!comp` when `UPp = 0`), and `UPv = (URa != URb) | UPq`. The
`_nopred` forms discard `UPu`/`UPv` (`UPT`) and act as `UPq = 0` (`!UPT`)
([`../../sm90/instr/imnmx.md`](../../sm90/instr/imnmx.md) § Verified: SM120 (Blackwell+) extended
form).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — integer/address row of the 46-form sweep: 256 independent
  operations in exactly 261 clocks, `T(N) = N + 5`, one op/clock after a five-clock timing
  boundary ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — it is one of the four forms the fixed-throughput table measures at 0.975
  inst/clock (`UFADD`, `UFFMA`, `UFMUL`, `UIMNMX`), and its source-number/destination-parity
  sweeps belong to the URF row model: two distinct source rows give about 0.5 inst/clock, three
  about 0.333 (same note § Uniform RF is organized as 20 rows of four 32-bit words).
- **RTX 5090** — the probe spelling is `UIMNMX URd, UR8, UR9, UPT`, both sources in the single row
  UR8--UR11 with the predicate destination disabled, so the timed body isolates the compare from
  operand collection; `UIMNMX` is also an `OPS` entry of the row/actor probe
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py),
  [`probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py)).
- **RTX 5090 (GB202, sm_120)** — functional verification confirms the exact model above across
  `S32`/`U32`/`S64`/`U64`, both `UPp` (`UPT` = MIN, `!UPT` = MAX) and `UPq` (`!UPT` normal,
  `UPT` force-select) polarities, `UPu`/`UPv` predicate outputs, `_nopred` forms, and immediate
  `Sb` ([`test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py)).

## sm_90 ↔ sm_120

`UIMNMX` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UIMNMX` 3× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_urf.py`](../../../tests/asm_construct/probe_udp_urf.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_tier_a_sm120.py`](../../../tests/asm_construct/test_tier_a_sm120.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uimnmx_64__URIR_URsIUR` | `0x1885` | `[/fmt] :UPu :UPv :URd :URa *:Sb [!]:UPp [!]:UPq` |
| `uimnmx_64__UUU_URURUR` | `0x1285` | `[/fmt] :UPu :UPv :URd :URa :URb [!]:UPp [!]:UPq` |
| `uimnmx_64_nopred__URIR_URsIUR` *(ALT)* | `0x1885` | `[/fmt] :UPu :UPv :URd :URa *:Sb [!]:UPp` |
| `uimnmx_64_nopred__UUU_URURUR` *(ALT)* | `0x1285` | `[/fmt] :UPu :UPv :URd :URa :URb [!]:UPp` |
| `uimnmx__URIR_URsIUR` | `0x1885` | `/FMT("S32"):fmt :UPu :UPv :URd :URa *:Sb [!]:UPp [!]:UPq` |
| `uimnmx__UUU_URURUR` | `0x1285` | `/FMT("S32"):fmt :UPu :UPv :URd :URa :URb [!]:UPp [!]:UPq` |
| `uimnmx_nopred__URIR_URsIUR` *(ALT)* | `0x1885` | `/FMT("S32"):fmt :UPu :UPv :URd :URa *:Sb [!]:UPp` |
| `uimnmx_nopred__UUU_URURUR` *(ALT)* | `0x1285` | `/FMT("S32"):fmt :UPu :UPv :URd :URa :URb [!]:UPp` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32`, `64` |
| `ILABEL_URa_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32`, `64` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32`, `64` |
| `ISRC_B_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UIMNMX_Ib`, ``SIDL_NAMES@UIMNMX_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uimnmx_64__URIR_URsIUR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [74:73] | `space` | 2 | *fmt |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [63:32] | `Ra_offset` | 32 | `Sb` |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [79:77] | `Pq` | 3 | `UPq` |
| [80:80] | `ftz` | 1 | UPq@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uimnmx_64__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_64__URIR_URsIUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimnmx_64__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_64__URIR_URsIUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uimnmx_64__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx_64__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_64__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimnmx_64__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_64__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uimnmx_64__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimnmx_64__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uimnmx_64__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx_64_nopred__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_64_nopred__URIR_URsIUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimnmx_64_nopred__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_64_nopred__URIR_URsIUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uimnmx_64_nopred__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx_64_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_64_nopred__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URd is misaligned |
| `uimnmx_64_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_64_nopred__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `uimnmx_64_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimnmx_64_nopred__UUU_URURUR` | `MISALIGNED_REG_ERROR` | Uniform register Sb is misaligned |
| `uimnmx_64_nopred__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimnmx__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx_nopred__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_nopred__URIR_URsIUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_nopred__URIR_URsIUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uimnmx_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `uimnmx_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uimnmx_nopred__UUU_URURUR` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `uimnmx_nopred__UUU_URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UIMNMX`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
