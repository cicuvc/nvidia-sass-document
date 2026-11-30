# LDTRAM — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LDTRAM` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x13ad`, **1 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Per-vertex / barycentric attribute load:** `LDTRAM{mode} Rd, a[srcAttr][:URa + off]` reads one
triangle-vertex attribute out of triangle attribute storage (`ISRC_A_OPERAND_TYPE =
TRAM_ADDRESS`, 32-bit).  The single `mode` bit [72] picks the result width: `AB` writes a
64-bit even-aligned pair containing the **A and B** vertex values, `C` writes the 32-bit **C**
vertex value — the dump encodes this as `IDEST_SIZE = 32 + ((mode==AB))*32`, hence the
`MISALIGNED_REG_ERROR` condition on `Rd`.  The address is the immediate `a[...]` attribute
index plus an optional uniform base and a scaled 8-bit uniform index (`URa_offset SCALE 4` at
[71:64]); sm120 widens the base to an 8-bit `URa` at [31:24] where sm75 used a 6-bit
`cbu_state` field at [29:24].

Opcode `0x13ad`, `mio_pipe`, `$VQ_AGU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD` (decoupled, so
consumers wait the write scoreboard).  `VALID_IN_SHADERS` is pixel-shader plus trap only and
the dump's condition is "Can only be used with PS".  This is *not* ordinary interpolation: each
vertex's attribute is delivered separately so the shader can combine them with explicit
barycentric weights ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Graphics-observed
semantics).

## Measured behaviour

- **GB20x (sm_120)** — fragment shaders declaring `pervertexEXT in vec4 colors[3]` lower to
  interleaved `LDTRAM.AB R12, a[0x80]` / `LDTRAM.C R1, a[0x80]` pairs over the same attribute
  offsets: the `AB` form is the 64-bit pair holding the A and B vertex values and the `C` form
  the 32-bit C vertex value, matching triangle vertex storage rather than an interpolated
  result ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Graphics-observed semantics).
- **Not measured** — no LDTRAM-specific latency, throughput or scoreboard-boundary number
  exists on any part; the graphics capture above is the only measured evidence, and no
  non-barycentric caller was found in the tested Vulkan paths
  ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Open questions).

## sm_90 ↔ sm_120

Present in both dumps: **1** sm_90 CLASS variant(s) vs **1** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| architecture note | [`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) | mentions `LDTRAM` 5× |
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `LDTRAM` 3× |
| architecture note | [`sm75/instr/ipa.md`](../../sm75/instr/ipa.md) | mentions `LDTRAM` 1× |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ldtram_` | `0x13ad` | `[/mode] :Rd A:srcAttr[ :URa + *:URa_offset ]` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `32 + ((mode==`MODE_ldtram@AB))*32` |
| `ILABEL_URa_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@LDTRAM` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_PS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`ldtram_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | `mode` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `URa` |
| [71:64] | `Ra_URc` | 8 | `URa_offset SCALE 4` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ldtram_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with PS |
| `ldtram_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `ldtram_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ldtram_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldtram_` | `OOR_REG_ERROR` | Register is out of range |
| `ldtram_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `LDTRAM`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
