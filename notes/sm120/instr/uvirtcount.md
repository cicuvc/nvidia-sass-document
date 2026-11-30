# UVIRTCOUNT — sm120 (Blackwell (GB20x)) compute instruction

<!-- notes-status -->
**Status:** active  
**Evidence:** spec  
**Tier confidence:** high  
**Last verified:** unknown (ISA dump, not a probe)  
**Probe:** `sm120_instructions.txt` via `sm120.json`, re-rendered by `tools/sm120_instr_notes.py`; silicon claims are attributed to the note that measured them
**Open items:** see below  
**Audit:** `tools/notes_audit.py` · basis: rendered by `tools/sm120_instr_notes.py` from the ISA dump plus in-place curated Semantics / Measured behaviour

## Conclusion

`UVIRTCOUNT` — `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD`, compute pipe(s) `udp_pipe`; opcode(s) `0x84c`, `0x144c`, **4 CLASS**
in the `sm120` dump.  Everything below is read out of the ISA description: the encoding,
the operand shape and the legal-encoding conditions are the dump's claims, not measured
behaviour.  Measured behaviour that exists in the repo is summarised under *Measured
behaviour* with the note it came from; *Measurement status* says whether an sm_120
probe of this mnemonic exists.

## Semantics

**Uniform virtual-count / pool operation:** `UVIRTCOUNT[.op][.pool] {URa | imm}` is the
uniform-datapath bookkeeping operation the `tcgen05` allocator executes when the owner warp
relinquishes allocation permission; the dump exposes `/op` and `/pool` slots, a `/one` alternate
class, and a uniform-register and an immediate form on two opcodes.  The observed spelling, and
the last allocator action of the 1-CTA TMEM path, is `UVIRTCOUNT.DEALLOC.SMPOOL 0x80`
([`sm100/instr/utcatomsws.md`](../../sm100/instr/utcatomsws.md) § Hand-assembled execution and
cubin ABI).

4 CLASS in the sm120 dump.  The type is `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` on `udp_pipe`
(`$VQ_UNORDERED`), `IDEST_SIZE` is 0 and `MIN_WAIT_NEEDED` is 1, with `src_rel_sb`/`dst_wr_sb`
both pinned `*7`; there is no data result, so only `req_bit_set` orders it, and the conditions are
CS-only plus a `URa` range check.

## Measured behaviour

- **B200 (sm_100a)** — the hand-assembled 1-CTA TMEM alloc/dealloc kernel containing
  `UVIRTCOUNT.DEALLOC.SMPOOL 0x80` ran to completion on a Modal B200 and returned the first
  allocation at TMEM column `0x0`; its bytes match the nvcc lowering of that path
  ([`sm100/instr/utcatomsws.md`](../../sm100/instr/utcatomsws.md) § Hand-assembled execution and
  cubin ABI).
- **B200 (sm_100a)** — relinquish does **not** clear the CBU `ATEXIT_PC`: two samples in one
  launch, one before and one after the elected lane executed `UVIRTCOUNT.DEALLOC.SMPOOL` plus the
  reserved-state store, were identical (`0x00002b6df75aa480`), so the at-exit PC stays armed.
- **B200 (sm_100a)** — scope is warp-group, not lane: with a global store after relinquish ptxas
  kept `UVIRTCOUNT.DEALLOC.SMPOOL` unconditional at warp-group scope and predicated only the
  reserved-state `STS.U8` on the elected-lane predicate.
- **No GB202 (sm_120) measurement** — nothing times or probes `UVIRTCOUNT` on sm_120 silicon, so
  its sm_120 behaviour is known only from the dump.

## sm_90 ↔ sm_120

`UVIRTCOUNT` has **no counterpart in the sm_90 dump** — it is a Blackwell-only instruction.  Its operand shapes and encodings exist only in the sm_120 description above; no sm_90 note can confirm its behaviour by analogy.

## Where the evidence lives

| kind | source | what it holds |
|---|---|---|
| pipe evidence | [`udp_urf_topology.md`](../udp_urf_topology.md) | uniform datapath: one fixed scalar UDP instruction/clock |
| architecture note | [`sm100/OVERVIEW.md`](../../sm100/OVERVIEW.md) | mentions `UVIRTCOUNT` 2× |
| architecture note | [`sm100/instr/uvirtcount.md`](../../sm100/instr/uvirtcount.md) | mentions `UVIRTCOUNT` 2× |
| architecture note | [`sm103/instr/uvirtcount.md`](../../sm103/instr/uvirtcount.md) | mentions `UVIRTCOUNT` 2× |
| measurement registry | [`measurements_index.md`](../measurements_index.md) | machine index of every sm_120 measurement and the note holding it |

<!-- generated:isa-notes:begin -->
## Variants

| CLASS | opcode | operands (FORMAT-derived) |
|---|---|---|
| `uvirtcount__UR` | `0x144c` | `[/op] [/pool] :URa` |
| `uvirtcount__imm` | `0x84c` | `[/op] [/pool] *:Sa` |
| `uvirtcount_one__UR` *(ALT)* | `0x144c` | `[/one] [/op] [/pool] :URa` |
| `uvirtcount_one__imm` *(ALT)* | `0x84c` | `[/one] [/op] [/pool] *:Sa` |

## Properties

| property | value(s) |
|---|---|
| `ILABEL_URa_SIZE` | `32` |
| `INSTRUCTION_TYPE` | `INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD` |
| `ISRC_A_SIZE` | `32` |
| `MEM_SCBD` | `NONE` |
| `MEM_SCBD_TYPE` | `BARRIER_INST` |
| `MIN_WAIT_NEEDED` | `1` |
| `SIDL_NAME` | ``SIDL_NAMES@UVIRTCOUNT_UR`, ``SIDL_NAMES@UVIRTCOUNT_imm` |
| `VALID_IN_SHADERS` | `(1<<ISHADER_TRAP)+(1<<ISHADER_CS)+0` |
| `VIRTUAL_QUEUE` | `$VQ_UNORDERED` |

## Encoding

Bit map of the first layout (`uvirtcount__UR`); the other CLASSes differ in their
modifier fields, enumerated in *Variants*:

| bits | field | width | source |
|---|---|---:|---|
| [14:12] | `Pg` | 3 | `UPg` |
| [15:15] | `Pg_not` | 1 | UPg@not |
| [91:91]+[11:0] | `opcode` | 13 | Opcode |
| [31:24] | `Ra` | 8 | `URa` |
| [121:116] | `req_bit_set` | 6 | `req_bit_set` |
| [115:113] | `src_rel_sb` | 3 | *7 |
| [112:110] | `dst_wr_sb` | 3 | *7 |
| [103:102] | `pm_pred` | 2 | `pm_pred` |
| [124:122]+[109:105] | `opex` | 8 | TABLES_opex_0(batch_t,usched_info) |

## Legal-encoding conditions

| CLASS | error | message |
|---|---|---|
| `uvirtcount__UR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `uvirtcount__UR` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `uvirtcount__UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uvirtcount__imm` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `uvirtcount__imm` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uvirtcount_one__UR` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `uvirtcount_one__UR` | `OOR_REG_ERROR` | Uniform register Sa is out of range |
| `uvirtcount_one__UR` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |
| `uvirtcount_one__imm` | `ILLEGAL_INSTR_ENCODING_ERROR` | Can only be used with CS |
| `uvirtcount_one__imm` | `ILLEGAL_INSTR_ENCODING_SASS_ONLY_ERROR` | Invalid combination of batch_t, usched_info |

## Pipe and latency

Compute pipe(s): `udp_pipe`.  Latency tables (true/output/anti dependency) are not transcribed
here; the dump's own latency section is the reference.

## Measurement status

No note under this mnemonic records a silicon measurement of `UVIRTCOUNT`.  The facts above come from the sources named in *Where the evidence lives* — the pipe-level sm_120 notes, a sibling instruction's note, or the probe that measured the surrounding behaviour — and each one states its host.  Everything else in this note is the ISA dump's claim, not silicon.

The per-architecture queue is [`MEASUREMENTS.md`](../MEASUREMENTS.md); add a probe result here when one exists.
## Architecture relationship

This mnemonic is also a compute instruction on: `sm100`, `sm103`, `sm107`.

## Open questions

Program-wide items (decoder round-trip, printed form) are tracked once per architecture in
[`../MEASUREMENTS.md`](../MEASUREMENTS.md); anything specific to this mnemonic belongs here.
<!-- generated:isa-notes:end -->
