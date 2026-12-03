# UPLOP3 — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UPLOP3` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `udp_pipe`; opcode(s) `0x89c`, `0x129d`, `0x129e`, `0x129f`, **9 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform-predicate three-input logic:** one or two uniform-predicate outputs from an 8-bit
truth table over three predicate inputs — `UPu` from `uimm8`, and on the two-output forms
`UPv` from `vimm8`; every input has its own independent `[!]` negate.  `uimm8` is split
across [76:72]+[66:64] and `vimm8` sits at [23:16]; the one-output forms pin the second
output field (`cop` [86:84]) ([`sm90/instr/uplop3.md`](../../sm90/instr/uplop3.md)
§ Semantics, § Modifiers).  The `LOP` flavour selects a named operation
(`AND`/`XOR`/`SEL`/`OR`) through the 16-bit `lop` field at [76:72]+[66:64]+[23:16] — the two
LUT byte positions read as one field — instead of reading them as two tables.

9 CLASS: the 0-register forms on `0x89c`, and 1/2/3-register forms on `0x129d`, `0x129e`,
`0x129f`, where uniform registers feed the predicate inputs through a `SIGN`-only modifier
(the sign bit of each source *is* the predicate input).  Predicate inputs are `UPp` [89:87],
`UPq` [79:77], `UPr` [70:68], outputs `UPu` [83:81] and `UPv` [86:84].

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the truth-table index order is `(r, q, p)`, the same
  `p`/`r` swap `ULOP3` shows: `UPu = uimm8[(UPr) | (UPq)<<1 | (UPp)<<2]` and
  `UPv = vimm8[(UPr) | (UPq)<<1 | (UPp)<<2]`.  Verified with `uimm8` over all 8 input
  combinations × 4 LUTs, `vimm8` over 16 combinations, `!UPr` negation, and the
  1-output alternate form; outputs are read back through `UP2UR`'s UPR bitmask
  ([`test_uplop3.py`](../../../tests/asm_construct/test_uplop3.py) header,
  [`sm90/instr/uplop3.md`](../../sm90/instr/uplop3.md) § Semantics).
- **RTX 5090 (GB202, sm_120)** — the two-output form keeps the one-op/clock UDP slope: the
  sweep's uniform-predicate class (`UISETP`, `UFSETP`, two-output `UPLOP3`, `UPSETP`,
  `UP2UR`) takes exactly 261 clocks for 256 independent operations, and the note singles out
  the two-UP-output `UPLOP3` as retaining that slope
  ([`../udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **Not measured**: the register-input (1/2/3-reg) variants, the `LOP` mode, and `PAND`
  (`pop`) — only the 0-register LUT forms were exercised on silicon.
- **RTX 5090 (GB202, sm_120)** — register-input `UPLOP3.LUT.SIGN` (`0x129f`) verified across all 8 `(URa[31], URb[31], URc[31])` sign-bit states (`0xe8` majority / `0x96` parity, 8/8 exact) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

Present in both dumps: **9** sm_90 CLASS variant(s) vs **9** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/uplop3.md`](../../sm90/instr/uplop3.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics, § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `2026-08` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `UPLOP3` 3× |
| architecture note | [`sm100/instr/uplop3.md`](../../sm100/instr/uplop3.md) | mentions `UPLOP3` 2× |
| architecture note | [`sm103/instr/uplop3.md`](../../sm103/instr/uplop3.md) | mentions `UPLOP3` 2× |
| decoder | [`tools/decode_uplop3.py`](../../../tools/decode_uplop3.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_uplop3.py`](../../../tests/asm_construct/test_uplop3.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_udp_arithmetic.py`](../../../tests/asm_construct/probe_udp_arithmetic.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uplop3_1out_` *(ALT)* | `0x89c` | `[/lop] :UPu [!]:UPp [!]:UPq [!]:UPr` |
| `uplop3_lut_1out_` *(ALT)* | `0x89c` | `[/lut] :UPu [!]:UPp [!]:UPq [!]:UPr *:uimm8` |
| `uplop3_lut_1out_1reg__URURUR` *(ALT)* | `0x129d` | `[/lut] :UPu [!]:UPp :URb [/sign_b] [!]:UPr *:uimm8` |
| `uplop3_lut_1out_2reg__URURUR` *(ALT)* | `0x129e` | `[/lut] :UPu [!]:UPp :URb [/sign_b] :URc [/sign_c] *:uimm8` |
| `uplop3_lut_1out_3reg__URURUR` *(ALT)* | `0x129f` | `[/lut] :UPu :URa [/sign_a] :URb [/sign_b] :URc [/sign_c] *:uimm8` |
| `uplop3_lut_2out_` | `0x89c` | `[/lut] :UPu :UPv [!]:UPp [!]:UPq [!]:UPr *:uimm8 *:vimm8` |
| `uplop3_lut_2out_1reg__URURUR` | `0x129d` | `[/lut] :UPu :UPv [!]:UPp :URb [/sign_b] [!]:UPr *:uimm8 *:vimm8` |
| `uplop3_lut_2out_2reg__URURUR` | `0x129e` | `[/lut] :UPu :UPv [!]:UPp :URb [/sign_b] :URc [/sign_c] *:uimm8 *:vimm8` |
| `uplop3_lut_2out_3reg__URURUR` | `0x129f` | `[/lut] :UPu :UPv :URa [/sign_a] :URb [/sign_b] :URc [/sign_c] *:uimm8 *:vimm8` |

## Properties

| property | value(s) |
|---|---|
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
| `SIDL_NAME` | ``SIDL_NAMES@UPLOP3_0`, ``SIDL_NAMES@UPLOP3_1_UR`, ``SIDL_NAMES@UPLOP3_2_UR`, ``SIDL_NAMES@UPLOP3_3_UR` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`uplop3_1out_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [76:72]+[66:64]+[23:16] | `lop` | 16 | `lop` |
| [83:81] | `Pu` | 3 | `UPu` |
| [86:84] | `cop` | 3 | *7 |
| [89:87] | `Pp` | 3 | `UPp` |
| [90:90] | `memdesc` | 1 | UPp@not |
| [79:77] | `Pq` | 3 | `UPq` |
| [80:80] | `ftz` | 1 | UPq@not |
| [70:68] | `Pr` | 3 | `UPr` |
| [71:71] | `bval` | 1 | UPr@not |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_1(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uplop3_1out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_1out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_1out_1reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_1out_1reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_1out_2reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_1out_2reg__URURUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uplop3_lut_1out_2reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_1out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uplop3_lut_1out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_1out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uplop3_lut_1out_3reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_2out_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_2out_1reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_2out_1reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_2out_2reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_2out_2reg__URURUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uplop3_lut_2out_2reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uplop3_lut_2out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `uplop3_lut_2out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `uplop3_lut_2out_3reg__URURUR` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `uplop3_lut_2out_3reg__URURUR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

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
