## Semantics

**Hardware work-stealing request:** `UGETNEXTWORKID.SELFCAST [URa], [URb]` asks the work
distributor to cancel a not-yet-launched cluster and take over its work items; the 16-byte opaque
handle is written to shared memory at the 16-byte-aligned `[URa]`, completion is signalled through
the mbarrier at `[URb]`, and software decodes the handle with ordinary `LDS.128`, `ISETP`/`LOP3`
and `SHF` ([`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md)
§ `UGETNEXTWORKID`).  PTX `clusterlaunchcontrol.try_cancel`/`query_cancel` are its software side,
and it is the only hardware work-stealing primitive.

2 CLASS in the sm120 dump over opcode `0x13ca` (`ugetnextworkid_` and the `/one` ALT): `cast`[72]
selects SELFCAST (0) / BROADCAST (1), `URa` is 64-bit and `URb` 32-bit, and the two are an
**adjacent pair** fused into the 8-bit `Ra` field by `TABLES_URa_0(URa,URb)`, so `URb = URa + 1`.
Type `INST_TYPE_DECOUPLED_RD_SCBD`, `$VQ_WORKID = 43`, `MIN_WAIT_NEEDED` 6, CS/Trap-only.  The
captured lowering is `ELECT P1, URZ, PT` then `UGETNEXTWORKID.SELFCAST [UR6], [UR7]`
(`Lo64 0x00000000060073ca`, `Hi64 0x000fd80008000000`, `cast=0`).

## Measured behaviour

- **No sm_120-silicon measurement exists** — the mnemonic is absent from the sm_90 dump
  ([`../index.md`](../index.md) § Blackwell-only instructions referenced from these notes) and
  nothing in the repository times it on the RTX 5090.  The closest measured fact is the `sm_100a`
  (CUDA 13.1) resolution of the lowering: the leader-lane `ELECT` issues the async request, the
  response arrives through shared memory plus an mbarrier, and `query_cancel` produced no
  unrecognized instruction because it is pure `LDS.128`/`ISETP`/`LOP3`/`SHF` decode
  ([`sm100/instr/ugetnextworkid.md`](../../sm100/instr/ugetnextworkid.md) § Where UGETNEXTWORKID
  fits in the broader picture).
- **sm_100a** — the request is decoupled with `src_rel_sb` active, so the consumer waits on the
  mbarrier completed by the work distributor, not on a register scoreboard; the `ELECT` +
  leader-lane async dispatch matches `UTCATOMSWS`.
- **sm_100a** — the handle format stays unresolved (an opaque blob parsed by software), and when
  ptxas emits `BROADCAST` is open; neither is promoted here.
