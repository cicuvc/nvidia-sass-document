## Semantics

**Load effective PC:** writes the current instruction address into an even-aligned 64-bit GPR
pair `Rd:Rd+1` (`IDEST_SIZE = 64`, `Rd < R254`).  Two forms: `LEPC Rd` (opcode `0x34e`) writes
the plain PC, and `LEPC Rd, sImm58` (opcode `0x94e`) writes a PC-relative target, printed
resolved as `target = (instr_addr + 16) + sImm58` — next-instruction-relative, so the printed
operand is an absolute address, not the raw offset.  The `lepc_rel_` ALT CLASS shares opcode
`0x94e` and its bits, differing only in the `.REL` relocation modifier.  Both forms pin
`src_rel_sb`/`dst_wr_sb` to 7: `int_pipe`, fixed latency, no variable scoreboard.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — `LEPC Rd` returns the address of the LEPC instruction itself,
  for *both* the `0x34e` RRR and the `0x94e` PC+imm form (a single base `0x07167500` was
  consistent across the encodings), and `ULEPC URd` likewise returns the uniform PC
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Verified: LEPC is the correct PC base for
  indirect branches (SM120)).
- **RTX 5090** — LEPC + `JMX`/`JMXU` is the working jump-table idiom: `JMX` takes
  `target = register + off`, so the LEPC value is the correct base.  `TRAP_RETURN_PC` is *not*
  usable for this (unreliable across divergence)
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Verified: LEPC is the correct PC base…).
- **sm_90 capture (PTXAS printf lowering, CUDA 13.1)** — `CALL.ABS.NOINC` does not push a return
  address, so ptxas materialises it explicitly: `LEPC R20, 0x130` followed by
  `CALL.ABS.NOINC R8`, with the raw `sImm58 = 0x10` (one instruction, spanning the CALL) and
  `0x110 + 0x10 + 0x10 = 0x130`
  ([`sm90/instr/lepc.md`](../../sm90/instr/lepc.md) § Semantics (verified)).
- **Open**: the RRR form was never observed in sm_90 compiler output (BRX/CALL are
  self-relative there), and the `sImm58` operand has only been captured as a resolved target,
  never as a raw offset or `.REL` spelling.
