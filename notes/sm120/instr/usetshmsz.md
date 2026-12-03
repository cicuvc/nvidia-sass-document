# USETSHMSZ — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`USETSHMSZ` — `INST_TYPE_DECOUPLED_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x13c9`, `0x19c9`, **3 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Per-warp shared-memory bound and its commit:** `USETSHMSZ size` shrinks the issuing hardware
warp's shared-address bound to the immediate **total window top** `T` (the reserved 1 KiB prefix
included, so not a user-byte count), and `USETSHMSZ.FLUSH` submits the warp's current value to the
CTA allocator so the scheduler can backfill the released SRAM; a size may only decrease
([`sm90/instr/usetshmsz.md`](../../sm90/instr/usetshmsz.md) § `.FLUSH` and dynamic occupancy).

3 CLASS in the sm120 dump: `usetshmsz__Ib` (`0x19c9`, `UImm(20)` size `Sb`), `usetshmsz__URb`
(`0x13c9`, uniform-register size) and `usetshmsz__FLUSH` (no operand, bit [72]); `IDEST_SIZE` is
0, `ISRC_B_SIZE` 20/32, type `INST_TYPE_DECOUPLED_RD_SCBD` with `$VQ_USETSHMSZ`, so with no result
register only `req_bit_set`/`src_rel_sb` order it.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — strict monotone decrease: on a 4 KiB window `0x1000` is legal
  while `0x2000`/`0x8000` trap CUDA 715; after `0x200`, `0x400` is illegal though below the
  original `0x1000` while `0x100` stays legal, and `0x800 → 0x400 → 0x200 → 0x100 → 0x80 → 0x0`
  all execute.  Values must be multiples of 128 B — `0x0`, `0x80`, `0x100`, `0x180`, `0x1000`
  pass, `0x40`, `0x7F`, `0x101`, `0x1C0` trap 715 — and the UR form obeys the same rules.
- **RTX 5090** — the state is per hardware warp: shrinking warp 0 does not stop warp 1 using a
  high shared address, yet lanes 16--31 observe the smaller bound after only lanes 0--15 executed
  it.  A fresh bound is `0x400 + align_up(S,0x80)`, so `#pragma SHARED(0x1000)` makes `0x1400`
  legal and `0x1480` trap; after `0x200`, `@0x80` `STS/LDS` works while `@0x400` faults 700.
- **RTX 5090 (170-SM part)** — `.FLUSH` really returns SRAM: 5000 CTAs of block 32 over a 64 KiB
  declaration peak at 170 CTAs (1 CTA/SM) untouched, shrink-only or FLUSH-only, but shrink + FLUSH
  reaches 1360 CTAs (8 CTA/SM); block 64, 64 KiB→32 KiB + FLUSH, reaches 2 CTA/SM against 3 static.
- **RTX 5090** — after FLUSH the charge is exactly `T` with no second prefix, and
  `0x400 + align_up(S,0x80)` with the 102400-byte pool and 128-byte quantum reproduces backfill
  ([`../arch/shared_memory_allocator.md`](../arch/shared_memory_allocator.md) § Result); no growth
  protocol ever worked — `BAR.SYNC`, `.FLUSH`, `ACQSHMINIT`, unused-bit 73--90 sweeps and
  USETMAXREG-shaped `TRY_ALLOC` patterns all still trapped, and mixed FLUSH values faulted 719.

## sm_90 ↔ sm_120

Present in both dumps: **3** sm_90 CLASS variant(s) vs **3** sm_120 CLASS variant(s).

Operand shapes and opcodes are **identical** in the two dumps, so the sm_90-side encoding discussion applies unchanged; only the behaviour notes below are sm_120-specific.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| sm_90-side reference | [`sm90/instr/usetshmsz.md`](../../sm90/instr/usetshmsz.md) | the mnemonic's authoritative measured-behaviour note; sections: § Semantics (verified on silicon), § `.FLUSH` and dynamic occupancy (verified positive), § Verified encodings — Evidence `sm120-silicon`, Tier confidence `medium`, Last verified `unknown` |
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`arch/shared_memory_allocator.md`](../arch/shared_memory_allocator.md) | mentions `USETSHMSZ` 3× |
| architecture note | [`sm100/instr/usetshmsz.md`](../../sm100/instr/usetshmsz.md) | mentions `USETSHMSZ` 2× |
| architecture note | [`sm103/instr/usetshmsz.md`](../../sm103/instr/usetshmsz.md) | mentions `USETSHMSZ` 2× |
| decoder | [`tools/decode_usetshmsz.py`](../../../tools/decode_usetshmsz.py) | bit-exact decode against real encodings |
| test / probe | [`tests/asm_construct/probe_usetshmsz_allocator.py`](../../../tests/asm_construct/probe_usetshmsz_allocator.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_usetshmsz_grow.py`](../../../tests/asm_construct/probe_usetshmsz_grow.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/probe_usetshmsz_scope.py`](../../../tests/asm_construct/probe_usetshmsz_scope.py) | exercises the instruction (presence only) |
| test / probe | [`tests/asm_construct/test_usetshmsz.py`](../../../tests/asm_construct/test_usetshmsz.py) | exercises the instruction (presence only) |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `usetshmsz__FLUSH` | `0x19c9` | `[/flush]` |
| `usetshmsz__Ib` | `0x19c9` | `*:Sb` |
| `usetshmsz__URb` | `0x13c9` | `:URb` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URb_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_RD_SCBD` |
| `ISRC_B_SIZE` | `20`, `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@USETSHMSZ_Ib`, ``SIDL_NAMES@USETSHMSZ_URb` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_USETSHMSZ` |

## Encoding

Bit map of the first layout (`usetshmsz__FLUSH`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [72:72] | `e` | 1 | *flush |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | VarLatOperandEnc(src_rel_sb) |
| [112:110] | `dst_wr_sb` | 3 | VarLatOperandEnc(dst_wr_sb) |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `usetshmsz__FLUSH` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetshmsz__FLUSH` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usetshmsz__Ib` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetshmsz__Ib` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `usetshmsz__URb` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `usetshmsz__URb` | `OOR_REG_ERROR` | Uniform register Sb is out of range |
| `usetshmsz__URb` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

Measured on an sm_120 part.  The source note records the host and the probe (`Evidence: sm120-silicon`, probe: `verified on silicon`); the facts that matter for decoding are summarised under *Measured behaviour* above, and the full record stays in that note.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`, `sm90`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
