# LDCU — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`LDCU` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, `INST_TYPE_DECOUPLED_WR_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13ac`, `0x15ac`, `0x17ac`, `0x19ac`, `0x1bac`, `0x1dac`, **8 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform constant load:** `LDCU` is the sm_120 spelling of sm_90 `ULDC` — a `udp_pipe` load out of constant
memory into the uniform register file (`URd` = 8-bit field at [23:16])
([`ASSEMBLER_MANUAL.md`](../../../ASSEMBLER_MANUAL.md) § 8).  Its eight CLASSes are three *source* families ×
{scalar, `.256`} × {with, without an optional uniform predicate}: bound `c[Sa_bank:Sa][URa + Sa_offset]`
(`0x17ac`, `.256` = `0x1dac`), register-indexed bank `c[URa][URb + Sa_offset]` (`0x1bac`, `.256` = `0x15ac`),
and a VA form `[URa + Sa_offset]` (`0x19ac`, `.256` = `0x13ac`)
([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py)).  Scalar classes carry `sz` =
`SZ_U8_S8_U16_S16_32_64_128` (default `"32"`; `.128` = four-register 4-aligned quad) plus `texunpack`; `.256`
classes replace `sz` with `word_mask` at [83:80]+[35:32], whose popcount gives `IDEST_SIZE` (bits 0-3) and
`IDEST2_SIZE` (bits 4-7).

The dump types them `INST_TYPE_DECOUPLED_WR_SCBD` / `INST_TYPE_DECOUPLED_RD_WR_SCBD` with `MEM_SCBD = NONE`
and `VIRTUAL_QUEUE = $VQ_LDCU`; unlike most `udp_pipe` ops the write scoreboard is a real encoded field
(`dst_wr_sb <= VarLatOperandEnc`) ([`uldc.md`](../../sm90/instr/uldc.md) § Semantics), so a consumer waits it
with `req={n}` rather than a stall budget — the fixed-latency UDP throughput rules do not transfer.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — size semantics verified end to end: 32-bit, `.U8`/`.S8`/`.U16`/`.S16`
  zero/sign-extend into `URd`, `.64` fills the pair **low word first**, `.128` fills a four-register quad
  from two contiguous 8-byte params ([`uldc.md`](../../sm90/instr/uldc.md) § Semantics).
- **RTX 5090** — the wr claim is load-bearing: a `req`-less read can see `0x0`, a freshly loaded UR's first
  read returns the *old* value (a dummy `UMOV` settles it), and with the `req` missing the producer shows
  non-monotonic stale/fresh (`0x0` at gap 0, stale at gap 6, fresh ≥ 8 in one run)
  ([`pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) § LDCU-specific artifacts).
- **RTX 5090** — write side: `LDCU.128` completes a four-word, aligned destination row at the same observed
  11-clock scoreboard boundary as `LDCU.32`/`.64`, and an overlapping same-subcore `UMOV` write storm does
  not move it; where the decoupled completion merges with the fixed UDP write ports stays unresolved
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Write-side bounds).
- **RTX 5090** — the bound form's `URa` is a **byte** offset (`URa=0` reads `0x55667788`, `URa=4` reads
  `0x11223344`, the halves of `0x1122334455667788`); `.256` `word_mask` is masked *compaction*, not a select:
  bit i picks 32-bit word i and the picked words pack into `URd` (bits 0-3) then `URd2` (bits 4-7), probed for
  masks `0x01` … `0xFF` ([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py)).
- **RTX 5090** — on the VA form `[!]UPp` is a **zero-fill enable, not a load guard**: an effective-true
  predicate zero-fills the destination, an effective-false one still loads, and the no-predicate ALT class
  always loads ([`probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py) § D).
- **RTX 5090** — [bindless CX](../../../launchprobe/LDC_CX.md) accepts a software-packed
  `(va >> 6) | ((size_bytes >> 4) << 51)` in an even UR pair. For a 256 B device allocation,
  `LDCU UR10, cx[UR6][UR8+0x4]` with UR8 = 16 read word 5 in all nine launches.

## sm_90 ↔ sm_120

`LDCU` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`udp_urf_topology.md`](../udp_urf_topology.md) | mentions `LDCU` 10× |
| architecture note | [`sm90/arch/pipe_forwarding.md`](../../sm90/arch/pipe_forwarding.md) | mentions `LDCU` 10× |
| architecture note | [`sm90/arch/assembler_sm90_port.md`](../../sm90/arch/assembler_sm90_port.md) | mentions `LDCU` 7× |
| test / probe | [`tests/asm_construct/probe_ldcu_variants.py`](../../../tests/asm_construct/probe_ldcu_variants.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_ldcu.py`](../../../tests/asm_construct/test_ldcu.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/archutil.py`](../../../tests/asm_construct/archutil.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_adu_topology.py`](../../../tests/asm_construct/probe_adu_topology.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `ldcu_256_const_RCR_` | `0x1dac` | `[/sz] :URd2 :URd C:Sa[:Sa_bank]* [:URa + *:Sa_offset] *:word_mask` |
| `ldcu_256_const_RCxR_` | `0x15ac` | `[/sz] :URd2 :URd CX:Sa[:URa][:URb + *:Sa_offset] *:word_mask` |
| `ldcu_256_ur_offs_` | `0x13ac` | `[/sz] :URd2 :URd [ :URa + *:Sa_offset ] *:word_mask [!]:UPp` |
| `ldcu_256_ur_offs_optional_upx_` *(ALT)* | `0x13ac` | `[/sz] :URd2 :URd [ :URa + *:Sa_offset ] *:word_mask` |
| `ldcu_const_RCR_` | `0x17ac` | `/SZ_U8_S8_U16_S16_32_64_128("32"):sz /TEXUNPACK("notexunpack"):texunpack :URd C:Sa[:Sa_bank]* [:URa + *:Sa_offset]` |
| `ldcu_const_RCxR_` | `0x1bac` | `/SZ_U8_S8_U16_S16_32_64_128("32"):sz /TEXUNPACK("notexunpack"):texunpack :URd CX:Sa[:URa][:URb + *:Sa_offset]` |
| `ldcu_ur_offs_` | `0x19ac` | `/SZ_U8_S8_U16_S16_32_64_128("32"):sz /TEXUNPACK("notexunpack"):texunpack :URd [ :URa + *:Sa_offset ] [!]:UPp` |
| `ldcu_ur_offs_optional_upx_` *(ALT)* | `0x19ac` | `/SZ_U8_S8_U16_S16_32_64_128("32"):sz /TEXUNPACK("notexunpack"):texunpack :URd [ :URa + *:Sa_offset ]` |

## Properties

| property | value(s) |
|---|---|
| `IDEST2_SIZE` | `(((word_mask >> 4) & 1) + ((word_mask >> 5) & 1) + ((word_mask >> 6) & 1) + ((word_mask >> 7) & 1)) * 32` |
| `IDEST_SIZE` | `((word_mask & 1) + ((word_mask >> 1) & 1) + ((word_mask >> 2) & 1) + ((word_mask >> 3) & 1)) * 32`, `32 + ((((sz==`SZ_U8_S8_U16_S16_32_64_128@"32")) && ((texunpack==`TEXUNPACK@TEXUNPACK)))*32 + (((sz==`SZ_U8_S8_U16_S16_32_64_128@"64")) && ((texunpack==`TEXUNPACK@notexunpack) || (texunpack==`TEXUNPACK@HDRUNPACK)))*32 + (((sz==`SZ_U8_S8_U16_S16_32_64_128@"64")) && ((texunpack==`TEXUNPACK@TEXUNPACK)))*96 + (((sz==`SZ_U8_S8_U16_S16_32_64_128@"128")) && ((texunpack==`TEXUNPACK@notexunpack)))*96)` |
| `ILABEL_URa_SIZE` | `32`, `64` |
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD`, `INST_TYPE_DECOUPLED_WR_SCBD` |
| `ISRC_A_SIZE` | `32`, `64` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@LDCU_256_CXb`, ``SIDL_NAMES@LDCU_256_CXbVA`, ``SIDL_NAMES@LDCU_256_CbURaOffs`, ``SIDL_NAMES@LDCU_CXb`, ``SIDL_NAMES@LDCU_CXbVA`, … (+1) |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_LDCU` |

## Encoding

Bit map of the first layout (`ldcu_256_const_RCR_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [79:72] | `imm8` | 8 | `URd2` |
| [23:16] | `Rd` | 8 | `URd` |
| [31:24] | `Ra` | 8 | `URa` |
| [58:54] | `Sa_bank` | 5 | ConstBankAddress0(Sa_bank,Sa_offset) |
| [53:37] | `Ra_offset` | 17 | ConstBankAddress0(Sa_bank,Sa_offset) |
| [83:80]+[35:32] | `word_mask` | 8 | `word_mask` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | 7 |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Uniform register URd2 is out of range |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ldcu_256_const_RCR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_const_RCR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_const_RCR_` | `INVALID_CONST_ADDR_ERROR` | INVALID_CONST_ADDR_LDC: Banks 18 through 23 are not allowed. |
| `ldcu_256_const_RCR_` | `INVALID_CONST_ADDR_ERROR` | INVALID_CONST_ADDR_LDC: Banks 8 through 31 are not allowed in CS. |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URd2 is out of range |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ldcu_256_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URa |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ldcu_256_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Uniform register URd2 is out of range |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Uniform register Sa is misaligned |
| `ldcu_256_ur_offs_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_ur_offs_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Uniform register URd2 is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Uniform register Sa is misaligned |
| `ldcu_256_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_256_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_256_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_256_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination |
| `ldcu_const_RCR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ldcu_const_RCR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid texunpack field value |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ldcu_const_RCR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .TEXUNPACK and .HDRUNPACK only support 32-bit or 64-bit sizes) |
| `ldcu_const_RCR_` | `INVALID_CONST_ADDR_ERROR` | INVALID_CONST_ADDR_LDC: Banks 18 through 23 are not allowed. |
| `ldcu_const_RCR_` | `INVALID_CONST_ADDR_ERROR` | INVALID_CONST_ADDR_LDC: Banks 8 through 31 are not allowed in CS. |
| `ldcu_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ldcu_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid texunpack field value |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URa is out of range |
| `ldcu_const_RCxR_` | `MISALIGNED_REG_ERROR` | Uniform register URa is misaligned |
| `ldcu_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed uniform register URa |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Uniform register URb is out of range |
| `ldcu_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCxR_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_const_RCxR_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_const_RCxR_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .TEXUNPACK and .HDRUNPACK only support 32-bit or 64-bit sizes) |
| `ldcu_ur_offs_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ldcu_ur_offs_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid texunpack field value |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `ldcu_ur_offs_` | `MISALIGNED_REG_ERROR` | Uniform register Sa is misaligned |
| `ldcu_ur_offs_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .TEXUNPACK and .HDRUNPACK only support 32-bit or 64-bit sizes) |
| `ldcu_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `ldcu_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid texunpack field value |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Uniform register URd is out of range |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `ldcu_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Uniform register Sa is misaligned |
| `ldcu_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_optional_upx_` | `OOR_REG_ERROR` | Register is out of range |
| `ldcu_ur_offs_optional_upx_` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `ldcu_ur_offs_optional_upx_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .TEXUNPACK and .HDRUNPACK only support 32-bit or 64-bit sizes) |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `LDCU`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
