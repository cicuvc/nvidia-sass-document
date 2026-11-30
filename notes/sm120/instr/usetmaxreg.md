# USETMAXREG — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`USETMAXREG` — `INST_TYPE_DECOUPLED_RD_WR_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13c8`, `0x19c8`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Warp register-window reallocation:** `USETMAXREG.DEALLOC.CTAPOOL N` lowers the issuing warp's
absolute maximum GPR count to `N` and donates the difference to the CTA pool, while
`USETMAXREG.TRY_ALLOC.CTAPOOL UPu, N` raises it and reports success in `UPu`; these are the SASS
forms behind PTX `setmaxnreg.dec/inc.sync.aligned.u32`
([`sm90/instr/setmaxreg.md`](../../sm90/instr/setmaxreg.md) § PTX contract and lowering).

Two opcodes: `0x19c8` carries a 10-bit absolute count in `Sb[41:32]`, `0x13c8` takes it from
`URb[37:32]`.  `memType`[73:72] is 1 = DEALLOC / 2 = TRY_ALLOC (0/3 have no class), `watch`[74] is
the `.CTAPOOL` select and `UPu[83:81]` the alloc result (7 = none, the dealloc form); the sm90
dump names those two slots `num`/`sh`.  `IDEST_SIZE` is 0, the only pipe is `udp_pipe`, the type is
`INST_TYPE_DECOUPLED_RD_WR_SCBD` (`$VQ_UNORDERED`), so there is no data destination and only
`dst_wr_sb`/`req_bit_set` order it.  Conditions are CS-only plus an `URb` range check, and the
4 CLASS (`usetmaxreg__{Ib,URb}_{alloc,dealloc}`) omit the four `usetmaxregAlloc*` alternates the
sm90 dump also carries ([`sm90/instr/usetmaxreg.md`](../../sm90/instr/usetmaxreg.md) § Variants).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — native bounds are `8 <= N <= C` for DEALLOC and `C <= N <= 256`
  for TRY_ALLOC; the wrong direction or `N<8` traps with CUDA 715, and `N=C` is a legal no-op
  ([`sm90/instr/setmaxreg.md`](../../sm90/instr/setmaxreg.md) § Device-verified SASS semantics).
- **RTX 5090** — the pool is warpgroup-sized: a four-warp producer group going 128→64 funded a
  four-warp consumer going 128→192 while 128→200 failed, and a contended request is all-or-none —
  one requester returned 1 and the other 0 over `128/128/128` lanes.
- **RTX 5090** — the immediate is a one-register-granular absolute count, not `N/8`: 129, 231 and
  232 were accepted, and the usable window is `R0..R(N-3)` — after DEALLOC 64 `R61` works and
  `R62` faults, after TRY_ALLOC 192 `R189` works and `R190` faults.
- **RTX 5090** — released-then-reacquired registers read back as zero (`0xdeadbeef` released by
  128→64 and reacquired by 64→128 returned 0) — an implementation observation, not a contract.
- **RTX 5090** — `.inc` is blocking only in software (`NOP` backoff,
  `TRY_ALLOC.CTAPOOL UP0, N`, `BRA.U !UP0, retry`), one non-blocking SASS attempt per issue;
  patching out the cubin's `EIATTR_REG_RECONFIG` marker changed nothing.

## sm_90 ↔ sm_120

Present in both dumps: **8** sm_90 CLASS variant(s) vs **4** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/usetmaxreg.md`](../../sm90/instr/usetmaxreg.md) | the mnemonic's authoritative measured-behaviour note — Evidence `spec`, Tier confidence `high`, Last verified `unknown (ISA dump, not a probe)` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`CUBIN_STRUCTURE.md`](../../CUBIN_STRUCTURE.md) | mentions `USETMAXREG` 2× |
| architecture note | [`sm100/instr/usetmaxreg.md`](../../sm100/instr/usetmaxreg.md) | mentions `USETMAXREG` 2× |
| architecture note | [`sm103/instr/usetmaxreg.md`](../../sm103/instr/usetmaxreg.md) | mentions `USETMAXREG` 2× |
| decoder | [`tools/decode_setmaxreg.py`](../../../tools/decode_setmaxreg.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/test_usetmaxreg.py`](../../../tests/asm_construct/test_usetmaxreg.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_usetshmsz_grow.py`](../../../tests/asm_construct/probe_usetshmsz_grow.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `usetmaxreg__Ib_alloc` | `0x19c8` | `[/mode] [/pool] :UPu *:Sb` |
| `usetmaxreg__Ib_dealloc` | `0x19c8` | `[/mode] [/pool] *:Sb` |
| `usetmaxreg__URb_alloc` | `0x13c8` | `[/mode] [/pool] :UPu :URb` |
| `usetmaxreg__URb_dealloc` | `0x13c8` | `[/mode] [/pool] :URb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_WR_SCBD` |
| `ISRC_B_SIZE` | `10`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@USETMAXREG_Ib`, ``SIDL_NAMES@USETMAXREG_URb` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_UNORDERED` |

## Encoding

Bit map of the first layout (`usetmaxreg__Ib_alloc`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [73:72] | `memType` | 2 | *mode |
| [74:74] | `watch` | 1 | `pool` |
| [83:81] | `Pu` | 3 | `UPu` |
| [41:32] | `Sb` | 10 | `Sb` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `usetmaxreg__Ib_alloc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetmaxreg__Ib_alloc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usetmaxreg__Ib_dealloc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetmaxreg__Ib_dealloc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usetmaxreg__URb_alloc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetmaxreg__URb_alloc` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usetmaxreg__URb_alloc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usetmaxreg__URb_dealloc` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetmaxreg__URb_dealloc` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usetmaxreg__URb_dealloc` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No probe of `USETMAXREG` on an sm_120 part is recorded for this note.  The measured behaviour above is inherited from [`sm90/instr/usetmaxreg.md`](../../sm90/instr/usetmaxreg.md) (`Evidence: spec`), whose status block names the host that produced each number; nothing here upgrades this note's own tier.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
