# REDG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`REDG` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `mio_pipe`; opcode(s) `0x98e`, `0x9a6`, `0x198e`, `0x19a6`, **12 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

Fire-and-forget global-memory atomic reduction on `mio_pipe` (`INST_TYPE_DECOUPLED_RD_SCBD`, `dst_wr_sb` pinned to `7` = none, no return register `Rd`), lowering PTX `red.global.*`.  Two standalone opcode families (6 addressing variants each: `RaNonRZ`, `RaRZ`, uniform `Ra32`/`Ra64`/`RaRZ`, and uniform `memdesc` `desc[{URc,URc+1}][Ra+imm24]`):

- **Integer family (`0x98e` / uniform `0x198e`, `redg_int__*`):**
  - `RedOp` (`[89:87]`): `ADD=0`, `MIN=1`, `MAX=2`, `INC=3`, `DEC=4`, `AND=5`, `OR=6`, `XOR=7`.
  - `REDSSIZE` (`[75:73]`): `U32=0` (default), `S32=1`, `U64=2`, `S64=3`.  Legality: `INC`/`DEC` support `U32` only (modular wrap: `INC` wraps `old >= Rb ? 0 : old + 1`; `DEC` wraps `old == 0 || old > Rb ? Rb : old - 1`); `S64` is legal only for `MIN`/`MAX`; `ADD`/`AND`/`OR`/`XOR` support `U32`/`S32`/`U64` (even-aligned `{Rb, Rb+1}` for 64-bit).
- **Floating-point & vector family (`0x9a6` / uniform `0x19a6`, `redg_fp__*`):**
  - `ATOMICFPOPS` (`[89:88]`): `ADD=0`, `MIN=1`, `MAX=2` (`3` invalid).
  - `SZ_0` (`[87],[76:73]`): `F16x2.RN` (`0`), `F16x4.RN` (`1`), `F16x8.RN` (`2`), `BF16x2.RN` (`3`), `BF16x4.RN` (`4`), `BF16x8.RN` (`5`), `F32.FTZ.RN` (`9`), `F32x2.FTZ.RN` (`10`), `F32x4.FTZ.RN` (`11`), `F32.RN` (`12`), `F32x2.RN` (`13`), `F32x4.RN` (`14`), `F64.RN` (`15`).  64-bit sources require 2-aligned `{Rb,Rb+1}`, 128-bit sources require 4-aligned `{Rb..Rb+3}`.  `.MIN` and `.MAX` are legal **only on 16-bit packed types** (`F16x*`/`BF16x*`), not `F32` or `F64`.
- **Memory modifiers (shared by both families):**
  - `.E` (`[72]`): 64-bit global address `{Ra, Ra+1}` (vs `noe` 32-bit).
  - `COP` (`[86:84]`): L1 cache eviction policy shared with `LDG`/`STG`: `EF=0` (`.L1::evict_first` / `.cs`), `EN=1` (default, `.L1::evict_normal`), `EL=2` (`.L1::evict_last`), `LU=3` (`.lu`, last-use), `EU=4` (`.L1::evict_unchanged`), `NA=5` (`.L1::no_allocate`); `6..7` illegal.  Note that PTX `red.global` does not accept `.L1::*` modifiers (only `.L2::cache_hint`, which feeds the 64-bit descriptor in `desc[URc]` while keeping `COP=EN`), though the `REDG` hardware encoding accepts all 6 `COP` values.
  - `SEM`/`SCO`/`PRIVATE` packed via `TABLES_mem_0` into `[80:77]`: `WEAK` (default), `STRONG.{CTA,SM,VC,GPU,SYS}`, optional `.PRIVATE`.  Completion visibility is ordered by a subsequent `MEMBAR`/fence, not a write scoreboard.

## Measured behaviour

- **PTX→SASS lowering (`ptxas -arch=sm_120`, RTX 5090, GB202, sm_120):** `red.relaxed.{cta,gpu,sys}.global.*` lowers directly to `REDG.E.*.STRONG.{SM,GPU,SYS}` (`0x198e` int, `0x19a6` FP, using `desc[URc][Ra.64]`), including packed `F16x2.RN`, `BF16x2.RN`, `F32[.FTZ].RN`, `F32x2.FTZ.RN`, `F32x4.FTZ.RN`, and `F64.RN` (with `ptxas` often pre-reducing within a warp via `REDUX` for integer ops).  ([`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py).)
- **Scheduling observation in FlashAttention v2 backward (RTX 5090, GB202, sm_120):** the selected fp16 backward kernel contains 16 `REDG.E.ADD.F32.FTZ.RN.STRONG.GPU` instructions. Native ptxas assigns `stall=8` to 14 of them and `stall=1` to two; automatic scheduling assigns `stall=2` to the same 14 and `stall=1` to the other two. dQ/dK/dV remain bit-identical to native over four launches. This does not support an unconditional `MIN_WAIT_NEEDED=8` rule for this FP32 form. ([`flash_attn_v2_bwd_schedule.md`](../flash_attn_v2_bwd_schedule.md).)
- **Integer ops, 64-bit, `COP` & `SEM`/`SCO`/`PRIVATE` (RTX 5090, GB202, sm_120):** 23/23 silicon checks pass across 32 concurrent lanes hitting one address: `ADD.U32=528`, `MIN.S32=-16`, `MIN.U32=0`, `MAX.S32=15`, `MAX.U32=0xFFFFFFFF`, `INC` mod 10 `=2`, `DEC` mod 10 `=3`, `AND=0`, `OR=0xFFFFFFFF`, `XOR=0x12345658`; 64-bit `ADD.U64=0x100000210`, `MIN.S64=-16`, `MAX.S64=15`; all `COP` (`EF`/`EL`/`LU`/`EU`/`NA`), `WEAK`, `STRONG.{CTA,GPU,SYS}`, `STRONG.GPU.PRIVATE`, and uniform `desc` (`0x198e`) execute cleanly and return exact results (`32`).  ([`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py).)
- **FP/vector ops, FTZ & 16-bit `MIN`/`MAX` NaN semantics (RTX 5090, GB202, sm_120):** 16/16 silicon checks pass: `ADD.F32.RN=48.0`, `ADD.F32.RN` preserves denormal `0x00000001` (`=1`) while `ADD.F32.FTZ.RN` flushes it to `0`; `ADD.F64.RN=40.0`; `ADD.F32x2.RN=(32.0, 64.0)` and `ADD.F32x4.RN=(32.0, 64.0, 96.0, 128.0)`; `F16x2/4/8.RN` (`0x5000` = `32.0`) and `BF16x2/4/8.RN` (`0x4200` = `32.0`) all execute natively.  `MIN.F16x2.RN` skips incoming `qNaN` (`0x7e00`), retaining the non-NaN memory value (`+10.0 = 0x4900`) while reducing the other half (`2.0 = 0x4000`, `minNum` semantics).  ([`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py).)

## sm_90 ↔ sm_120

Present in both dumps: **12** sm_90 CLASS variant(s) vs **12** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| architecture note | [`semantic_gaps_rest.md`](../semantic_gaps_rest.md) | mentions `REDG` 4× |
| architecture note | [`sm90/arch/encoding_classification.md`](../../sm90/arch/encoding_classification.md) | mentions `REDG` 3× |
| architecture note | [`sm90/arch/memory_model.md`](../../sm90/arch/memory_model.md) | mentions `REDG` 3× |
| test / probe | [`tests/asm_construct/probe_redg_reds.py`](../../../tests/asm_construct/probe_redg_reds.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_atom.py`](../../../tests/asm_construct/test_atom.py) | exercises the instruction (presence only) |
| test / probe | [`tests/atom_order_test.cu`](../../../tests/atom_order_test.cu) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `redg_fp__RaNonRZ` | `0x9a6` | `/E("noe"):e [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ NonZeroRegister:Ra + *:Ra_offset ] :Rb` |
| `redg_fp__RaRZ` | `0x9a6` | `/E("noe"):e [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ ZeroRegister("RZ"):Ra + *:Ra_offset ] :Rb` |
| `redg_fp_uniform__Ra32` | `0x19a6` | `/E("noe"):e [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ :Ra [/input_reg_sz_32_dist] + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_fp_uniform__Ra64` | `0x19a6` | `[/e] [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ NonZeroRegister:Ra [/input_reg_sz_64_dist] + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_fp_uniform__RaRZ` *(ALT)* | `0x19a6` | `/E("noe"):e [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ ZeroRegister("RZ"):Ra + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_fp_uniform__memdesc` | `0x19a6` | `[/e] [/op] /COP("EN"):cop [/sz] /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private DESC:memoryDescriptor[:Ra_URc][:Ra [/input_reg_sz_64_dist] + *:Ra_offset] :Rb` |
| `redg_int__RaNonRZ` | `0x98e` | `/E("noe"):e [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ NonZeroRegister:Ra + *:Ra_offset ] :Rb` |
| `redg_int__RaRZ` | `0x98e` | `/E("noe"):e [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ ZeroRegister("RZ"):Ra + *:Ra_offset ] :Rb` |
| `redg_int_uniform__Ra32` | `0x198e` | `/E("noe"):e [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ :Ra [/input_reg_sz_32_dist] + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_int_uniform__Ra64` | `0x198e` | `[/e] [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ NonZeroRegister:Ra [/input_reg_sz_64_dist] + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_int_uniform__RaRZ` *(ALT)* | `0x198e` | `/E("noe"):e [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private [ ZeroRegister("RZ"):Ra + :Ra_URc + *:Ra_offset ] :Rb` |
| `redg_int_uniform__memdesc` | `0x198e` | `[/e] [/op] /COP("EN"):cop /REDSSIZE("U32"):sz /SEM("WEAK"):sem /SCO("nosco"):sco /PRIVATE("noprivate"):private DESC:memoryDescriptor[:Ra_URc][:Ra [/input_reg_sz_64_dist] + *:Ra_offset] :Rb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_Ra_SIZE` | `32`, `32 + ((e==`E@E))*32`, `64` |
| `ILABEL_Ra_URc_SIZE` | `32 + ((e==`E@E))*32`, `64` |
| `ILABEL_Rb_SIZE` | `32 + (((sz==`SZ_0@F16x4.RN) || (sz==`SZ_0@BF16x4.RN) || (sz==`SZ_0@F32x2.FTZ.RN) || (sz==`SZ_0@F32x2.RN) || (sz==`SZ_0@F64.RN))*32 + ((sz==`SZ_0@F16x8.RN) || (sz==`SZ_0@BF16x8.RN) || (sz==`SZ_0@F32x4.FTZ.RN) || (sz==`SZ_0@F32x4.RN))*96)`, `32 + ((sz==`REDSSIZE@U64) || (sz==`REDSSIZE@"64") || (sz==`REDSSIZE@S64))*32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_A_SIZE` | `32 + ((e==`E@E))*32`, `64` |
| `ISRC_B_SIZE` | `32 + (((sz==`SZ_0@F16x4.RN) || (sz==`SZ_0@BF16x4.RN) || (sz==`SZ_0@F32x2.FTZ.RN) || (sz==`SZ_0@F32x2.RN) || (sz==`SZ_0@F64.RN))*32 + ((sz==`SZ_0@F16x8.RN) || (sz==`SZ_0@BF16x8.RN) || (sz==`SZ_0@F32x4.FTZ.RN) || (sz==`SZ_0@F32x4.RN))*96)`, `32 + ((sz==`REDSSIZE@U64) || (sz==`REDSSIZE@"64") || (sz==`REDSSIZE@S64))*32` |
| `MEM_SCBD` | `NON_BARRIER_INT_INST` |
| `MEM_SCBD_TYPE` | `MEM_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@REDG_FP`, ``SIDL_NAMES@REDG_FP_URc`, ``SIDL_NAMES@REDG_INT`, ``SIDL_NAMES@REDG_INT_URc` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |
| `VIRTUAL_QUEUE` | `$VQ_AGU` |

## Encoding

Bit map of the first layout (`redg_fp__RaNonRZ`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | `e` |
| [89:88] | `op` | 2 | `op` |
| [86:84] | `cop` | 3 | `cop` |
| [87:87]+[76:73] | `sz` | 5 | `sz` |
| [31:24] | `Ra` | 8 | *Ra |
| [63:40] | `Ra_offset` | 24 | `Ra_offset` |
| [39:32] | `Rb` | 8 | `Rb` |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | 7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [80:77] | `mem` | 4 | TABLES_mem_0(sem,sco,private) |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp__RaNonRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_fp__RaNonRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register |
| `redg_fp__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register |
| `redg_fp__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp__RaRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_fp__RaRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra32` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra32` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra32` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra32` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_fp_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Uniform register URc is misaligned |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra64` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid op field value |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_fp_uniform__memdesc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_fp_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Uniform register URc is misaligned |
| `redg_fp_uniform__memdesc` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_fp_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `redg_fp_uniform__memdesc` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_fp_uniform__memdesc` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__memdesc` | `OOR_REG_ERROR` | Register is out of range |
| `redg_fp_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_fp_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .MIN and .MAX only support 16-bit data types) |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int__RaNonRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_int__RaNonRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register |
| `redg_int__RaNonRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int__RaNonRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int__RaNonRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int__RaRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_int__RaRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int_uniform__Ra32` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int_uniform__Ra32` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_int_uniform__Ra32` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int_uniform__Ra32` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__Ra32` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__Ra32` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__Ra32` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int_uniform__Ra32` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int_uniform__Ra64` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_int_uniform__Ra64` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_int_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Uniform register URc is misaligned |
| `redg_int_uniform__Ra64` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int_uniform__Ra64` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__Ra64` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__Ra64` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int_uniform__Ra64` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int_uniform__RaRZ` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Disallowed register Ra |
| `redg_int_uniform__RaRZ` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_int_uniform__RaRZ` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int_uniform__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__RaRZ` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__RaRZ` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int_uniform__RaRZ` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid cop field value |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid sz field value |
| `redg_int_uniform__memdesc` | `OOR_REG_ERROR` | Uniform register URc is out of range |
| `redg_int_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Uniform register URc is misaligned |
| `redg_int_uniform__memdesc` | `OOR_REG_ERROR` | Register Ra is out of range |
| `redg_int_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `redg_int_uniform__memdesc` | `OOR_REG_ERROR` | Register Rb is out of range |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of sem, sco, private |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Illegal specification of sem, sco, private |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `redg_int_uniform__memdesc` | `OOR_REG_ERROR` | Register is out of range |
| `redg_int_uniform__memdesc` | `MISALIGNED_REG_ERROR` | Register incorrectly aligned |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .S64 is only supported for .MIN and .MAX) |
| `redg_int_uniform__memdesc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: Only .U32 is supported for .INC and .DEC) |

## Pipe and latency

Compute pipe(s): `mio_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `REDG`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
