# UFSETP — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus the curated `instr_src` fragments

## Conclusion

`UFSETP` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x1253`, `0x1853`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-datapath FP32 compare written to two uniform predicates:** `@UPg
UFSETP.<fcomp>[.<bop>] UPu, UPv, URa, URb, [!]UPp`.  The layout is `UISETP`'s with the float
compare enum in place of the integer one: `fcomp` [79:76] is the 16-value enum
(`F LT EQ LE GT NE GE NUM NAN LTU EQU LEU GTU NEU GEU T`), `bop` [75:74] (field name `iswzA`)
is AND/OR/XOR with INVALID3 illegal, `ftz` is [80], the outputs are `UPu` [83:81] and the
second one `UPv` [86:84] (field name `cop`), and `UPp` [89:87]/[90] is the Bop input.  Both
register sources carry `-`/`||`.  There is no register destination — the class lists no
`IDEST_SIZE` — so [23:16] is unused.

Four CLASS: register/immediate × full/`_simple` (`_simple` drops `UPv` and the Bop), the
immediate replacing `URb` with `Sb` [63:32].  Unlike `UFSET` there is no BFONLY attribute, so
there is no `.BF` spelling.  `udp_pipe`, `INST_TYPE_COUPLED_MATH`, Blackwell-only
([`index.md`](../index.md) § Blackwell-only instructions).

Neither the dump nor a probe fixes the two-output convention for `UFSETP`; the same
[83:81]/[86:84] pair reads `UPu = comp bop UPp`, `UPv = !comp bop UPp` for
[`UISETP`](../../sm90/instr/uisetp.md).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — one of the 46 coupled-UDP forms: 256 independent operations in
  exactly 261 clocks, i.e. `T(N) = N + 5`; it is listed in the sweep's "uniform predicate" row
  with `UISETP`, two-output `UPLOP3`, `UPSETP` and `UP2UR`
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090** — the probe spelling is `UFSETP.EQ UP0, UR8, UR9`: both sources in one row and
  the predicate result never read back
  ([`probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py)).
- **RTX 5090** — the comparable measured semantics are the GPR `FSETP`'s: all 16 FCMP types
  behave (the `*U` ops true on NaN, `NUM`/`NAN` splitting ordered from unordered) and the
  second output is `(¬cmp) Bop Pp`, **not** `¬Pu`
  ([`sm90/instr/fsetp.md`](../../sm90/instr/fsetp.md) § Verified (SM120 bit-level verification)).
- **Not measured on the sm_120 part** — any `UFSETP` result: the `fcomp`/`bop` matrix, NaN
  handling, both predicate outputs, and the `Sb`/`_simple` classes.

## sm_90 ↔ sm_120

`UFSETP` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UFSETP` 1× |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ufsetp__URURUR_UUU` | `0x1253` | `[/fcomp] /FTZ("noftz"):ftz [/bop] :UPu :UPv [-] [||] :URa [-] [||] :URb [!]:UPp` |
| `ufsetp__URsIUR_URIR` | `0x1853` | `[/fcomp] /FTZ("noftz"):ftz [/bop] :UPu :UPv [-] [||] :URa :Sb [!]:UPp` |
| `ufsetp_simple__URURUR_UUU` *(ALT)* | `0x1253` | `[/fcomp] /FTZ("noftz"):ftz :UPu [-] [||] :URa [-] [||] :URb` |
| `ufsetp_simple__URsIUR_URIR` *(ALT)* | `0x1853` | `[/fcomp] /FTZ("noftz"):ftz :UPu [-] [||] :URa :Sb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `32` |
| `ISRC_B_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@UFSETP_Imm`, ``SIDL_NAMES@UFSETP_URb` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`ufsetp__URURUR_UUU`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:76] | `cmp` | 4 | `fcomp` |
| [80:80] | `ftz` | 1 | `ftz` |
| [75:74] | `iswzA` | 2 | `bop` |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | `UPv` |
| [31:24] | `Ra` | 8 | `URa` |
| [73:73] | `sz` | 1 | URa@absolute |
| [72:72] | `e` | 1 | URa@negate |
| [39:32] | `Rb` | 8 | `URb` |
| [62:62] | `Sb_absolute` | 1 | URb@absolute |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | URb@negate |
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
| `ufsetp__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `ufsetp__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsetp__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufsetp__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufsetp__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid bop field value |
| `ufsetp__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsetp__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufsetp_simple__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsetp_simple__URURUR_UUU` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `ufsetp_simple__URURUR_UUU` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ufsetp_simple__URsIUR_URIR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ufsetp_simple__URsIUR_URIR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UFSETP`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
