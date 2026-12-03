# OMMA — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`OMMA` — `INST_TYPE_COUPLED_MATH`, compute pipe(s) `fp16_pipe`; opcode(s) `0x47f`, **2 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**MXFP4 block-scaled tensor-core MMA:** `D = A × B + C` at m16n8k64 with 4-bit (e2m1)
elements, where each product is scaled by a per-32-column E8M0 factor:
`d = Σ_k (a·2^(eA−127))·(b·2^(eB−127)) + c`.  The sm_120 dump gives `OMMA` two CLASSes on
opcode `0x47f` — `omma_scale_` (dense) and `omma_sp_scale_` (adds `spformat` and
`sparseId`) — with operands `Rd, Ra, Rb, Rc, Re, Rh, URi`: `Re` is scale-A, `Rh` scale-B
and `URi` the uniform selector register.  `scaleVectorSz` is pinned to `2X`, and the
legal-encoding table rejects anything but E2M1 source formats with an E8 scale format
(`.2X only allows E2M1 srcfmts and E8 scalefmt`); `.168128` with 4-bit data requires
`sparseId == 0` ([`../instr/omma.md`](../instr/omma.md)).

The modifiers are one bit each rather than enums: `srcFmtA` is the `mode` bit [78],
`srcFmtB` the `op` bit [79], `scalefmt` the `memdesc` bit [82] and `scaleVectorSz` the
`nottid0` bit [83], decoded as E2M1/E0M3 and E8/UE4M3; `Re` [47:40], `Rh` [59:52] (with
reuse bit [51]) and `URi` [77:73]+[62:60] ([`decode_qmma.py`](../../../tools/decode_qmma.py)).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — e2m1 is packed 4 bits/element with no padding for
  `kind::mxf4`: sign bit 3, exponent bits 2-1 (bias 1), mantissa bit 0.  Probed values are
  `0x1 = 0.5` (subnormal), `0x2 = 1.0`, `0x6 = 4.0`, and the all-ones A·B sum over the 64
  k-products is 16 / 64 / 1024 respectively
  ([`hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) § OMMA.SF, run as
  [`test_omma.py`](../../../tests/asm_construct/test_omma.py)).
- **RTX 5090** — `2X` scaling is per 32-column block: **byte 0 of `Re` scales k 0..31 and
  byte 1 scales k 32..63**.  `Re = 0x017F7F80` gives `32·2 + 32·1 = 96`, a 2× scale gives
  128, and a zero scale gives 0 (`Rh` behaves likewise for B's two 32-row groups).
- **RTX 5090** — the `URi` selector is far more restricted here than on `QMMA.SF`: only
  `sel = 0` (byte-id 0) is legal, and other values fault `0x715`; `QMMA.SF` accepts
  `sel=0..3`.
- **RTX 5090** — the arithmetic is the GDFS path of the MMA-Sim model: exact fixed-point
  products, every 16 products summed with **F=35** fractional bits kept inside the group,
  E8M0 exponents added per 32-column block, aligned to `e_max`, RZ-truncated at F=35 and
  normalized to FP32 at bit 23.  The model is bit-exact on 32/32 random fragments, and the
  scale column is selected by the **A operand**, not by the nibble (a0×b0 → `Re` byte 0,
  a2×b1 → byte 1) ([`hmma_model.py`](../../../tools/hmma_model.py), `gdfs()`).
- **RTX 5090** — the SASS data bits [0:104] match nvcc's lowering of
  `mma.sync…kind::mxf4.block_scale.f32.e2m1.e2m1.f32.ue8m0` (`0x7ff0ff020404747f`,
  [`test_omma.py`](../../../tests/asm_construct/test_omma.py)).
- **RTX 5090** — the result is read only after NOP padding in the harness, consistent with
  the non-scoreboarded tensor-result rule measured for HMMA/QMMA/IMMA (at least 16 NOPs):
  [`gb202_compute_pipelines.md`](../gb202_compute_pipelines.md) § Tensor admission.
- **Not measured**: OMMA's admission/occupancy, its `E0M3`/`UE4M3` modifier combinations,
  and the `omma_sp_scale_` sparse path.
- **RTX 5090 (GB202, sm_120)** — `OMMA.SF.16864.F32.E2M1.E2M1.E8.2X` executes on GB202 silicon (`E2M1` `1.0`, `E8` scale `1.0`, `K=64` → exact `64.0`) ([`test_tier_b_sm120.py`](../../../tests/asm_construct/test_tier_b_sm120.py)).

## sm_90 ↔ sm_120

`OMMA` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`fp16_latency.md`](../fp16_latency.md) | coupled packed-FP latency (t+2 broadcast, F32 crossing) |
| architecture note | [`sm90/arch/assembler_sm90_port.md`](../../sm90/arch/assembler_sm90_port.md) | mentions `OMMA` 2× |
| architecture note | [`sm90/arch/hmma_fda_model.md`](../../sm90/arch/hmma_fda_model.md) | mentions `OMMA` 2× |
| architecture note | [`ARCH_DIFF.md`](../../ARCH_DIFF.md) | mentions `OMMA` 1× |
| decoder | [`tools/decode_qmma.py`](../../../tools/decode_qmma.py) | bit-exact decode against real encodings |
| model / tooling | [`tools/hmma_model.py`](../../../tools/hmma_model.py) | reference model or solver for the instruction |
| test / probe | [`tests/asm_construct/test_omma.py`](../../../tests/asm_construct/test_omma.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_scalar_pipe_catalog.py`](../../../tests/asm_construct/probe_scalar_pipe_catalog.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `omma_scale_` | `0x47f` | `[/sf] [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] [/scalefmt] /SCALEVECTORSZ("2X"):scaleVectorSz :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re :Rh :URi` |
| `omma_sp_scale_` | `0x47f` | `[/sf] [/sp] /SPFORMAT("TID"):spformat [/size] [/dstfmt] [/srcFmtA] [/srcFmtB] [/scalefmt] /SCALEVECTORSZ("2X"):scaleVectorSz :Rd [-] :Ra [-] :Rb :Rc [!]:UPp :Re :Rh :URi *:sparseId` |

## Properties

| property | value(s) |
|---|---|
| `IDEST_SIZE` | `128` |
| `ILABEL_Ra_SIZE` | `128` |
| `ILABEL_Rb_SIZE` | `128`, `64` |
| `ILABEL_Rc_SIZE` | `128` |
| `ILABEL_Re_SIZE` | `32`, `64` |
| `ILABEL_Rh_SIZE` | `32` |
| `ILABEL_URi_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_COUPLED_MATH` |
| `ISRC_A_SIZE` | `128` |
| `ISRC_B_SIZE` | `128`, `64` |
| `ISRC_C_SIZE` | `128` |
| `ISRC_E_SIZE` | `32`, `64` |
| `ISRC_H_SIZE` | `32` |
| `ISRC_I_SIZE` | `32` |
| `MASK_INSTR_PREDICATE` | `((spformat == `SPFORMAT@REGOFFSET)||(srcFmtA == `SRCFMTA@E0M3)||(srcFmtB == `SRCFMTA@E0M3))`, `((srcFmtA == `SRCFMTA@E0M3)||(srcFmtB == `SRCFMTA@E0M3))` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `0` |
| `SIDL_NAME` | ``SIDL_NAMES@OMMA_Rb_Rc_Scale` |
| `VALID_IN_SHADERS` | `ISHADER_ALL` |

## Encoding

Bit map of the first layout (`omma_scale_`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `Pg` |
| [15:15] | `Pg_not` | 1 | Pg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [80:80] | `ftz` | 1 | 0 |
| [81:81] | `input_reg_sz_32_dist` | 1 | *0 |
| [78:78] | `mode` | 1 | `srcFmtA` |
| [79:79] | `op` | 1 | `srcFmtB` |
| [82:82] | `memdesc` | 1 | `scalefmt` |
| [83:83] | `nottid0` | 1 | `scaleVectorSz` |
| [23:16] | `Rd` | 8 | `Rd` |
| [31:24] | `Ra` | 8 | `Ra` |
| [72:72] | `e` | 1 | Ra@negate |
| [39:32] | `Rb` | 8 | `Rb` |
| [63:63] | `input_reg_sz_32_100_dist` | 1 | Rb@negate |
| [71:64] | `Ra_URc` | 8 | `Rc` |
| [47:40] | `Re` | 8 | `Re` |
| [59:52] | `Rh` | 8 | `Rh` |
| [51:51] | `reuse_src_h` | 1 | `reuse_src_h` |
| [77:73]+[62:60] | `URi` | 8 | `URi` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_3(batch_t,usched_info,reuse_src_b) |
| [90:87] | `op` | 4 | TABLES_Pnz_0(UPp@not,UPp) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `omma_scale_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `omma_scale_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `omma_scale_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `omma_scale_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `omma_scale_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `omma_scale_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `omma_scale_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `omma_scale_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `omma_scale_` | `OOR_REG_ERROR` | Register Re is out of range |
| `omma_scale_` | `OOR_REG_ERROR` | Register Rh is out of range |
| `omma_scale_` | `OOR_REG_ERROR` | Uniform register URi is out of range |
| `omma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `omma_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `omma_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .2X only allows E2M1 srcfmts and E8 scalefmt) |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Rd is out of range |
| `omma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rd is misaligned |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Ra is out of range |
| `omma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Ra is misaligned |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Rb is out of range |
| `omma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rb is misaligned |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Rc is out of range |
| `omma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Rc is misaligned |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Re is out of range |
| `omma_sp_scale_` | `MISALIGNED_REG_ERROR` | Register Re is misaligned |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Register Rh is out of range |
| `omma_sp_scale_` | `OOR_REG_ERROR` | Uniform register URi is out of range |
| `omma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info, reuse_src_b |
| `omma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | ?DRAIN and ?WAITn_END_GROUP tokens are not allowed with .reuse |
| `omma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .2X only allows E2M1 srcfmts and E8 scalefmt) |
| `omma_sp_scale_` | `ILLEGAL_INSTR_ENCODING_ERROR` | Invalid instruction combination (reason: .168128 with 4-bit data requires sparseId == 0) |

## Pipe and latency

Compute pipe(s): `fp16_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `OMMA`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

Not a compute instruction on any other architecture dump in this repo.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
